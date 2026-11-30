#include <algorithm>
#include <arpa/inet.h>
#include <charconv>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

#include <unitree/common/time/time_tool.hpp>
#include <unitree/robot/channel/channel_factory.hpp>
#include <unitree/robot/g1/audio/g1_audio_client.hpp>

namespace {

constexpr std::size_t kChunkBytes = 96'000;  // 3 seconds of 16 kHz, mono, s16le.
constexpr std::size_t kPcmBytesPerSecond = 32'000;
constexpr auto kPlaybackLead = std::chrono::milliseconds(500);
constexpr auto kPlaybackDrain = std::chrono::milliseconds(750);
constexpr const char* kAppName = "g1_thai_chatbot";

struct WavData {
  std::vector<uint8_t> pcm;
  uint16_t channels = 0;
  uint16_t bits_per_sample = 0;
  uint32_t sample_rate = 0;
  uint16_t audio_format = 0;
};

uint16_t ReadU16(std::istream& input) {
  uint8_t bytes[2];
  input.read(reinterpret_cast<char*>(bytes), sizeof(bytes));
  return static_cast<uint16_t>(bytes[0] | (bytes[1] << 8));
}

uint32_t ReadU32(std::istream& input) {
  uint8_t bytes[4];
  input.read(reinterpret_cast<char*>(bytes), sizeof(bytes));
  return static_cast<uint32_t>(bytes[0] | (bytes[1] << 8) | (bytes[2] << 16) |
                               (bytes[3] << 24));
}

bool ReadWav(const std::string& filename, WavData* result, std::string* error) {
  std::ifstream input(filename, std::ios::binary);
  if (!input) {
    *error = "Cannot open WAV: " + filename;
    return false;
  }
  char riff[4], wave[4];
  input.read(riff, 4);
  (void)ReadU32(input);
  input.read(wave, 4);
  if (!input || std::memcmp(riff, "RIFF", 4) != 0 || std::memcmp(wave, "WAVE", 4) != 0) {
    *error = "Expected a RIFF/WAVE file";
    return false;
  }

  bool has_fmt = false;
  bool has_data = false;
  while (input && !(has_fmt && has_data)) {
    char chunk_id[4];
    input.read(chunk_id, 4);
    if (!input) break;
    const uint32_t size = ReadU32(input);
    if (!input) break;
    if (std::memcmp(chunk_id, "fmt ", 4) == 0) {
      if (size < 16) {
        *error = "Invalid fmt chunk";
        return false;
      }
      result->audio_format = ReadU16(input);
      result->channels = ReadU16(input);
      result->sample_rate = ReadU32(input);
      (void)ReadU32(input);  // byte rate
      (void)ReadU16(input);  // block align
      result->bits_per_sample = ReadU16(input);
      if (size > 16) input.seekg(static_cast<std::streamoff>(size - 16), std::ios::cur);
      has_fmt = true;
    } else if (std::memcmp(chunk_id, "data", 4) == 0) {
      result->pcm.resize(size);
      input.read(reinterpret_cast<char*>(result->pcm.data()), static_cast<std::streamsize>(size));
      if (!input) {
        *error = "Truncated data chunk";
        return false;
      }
      has_data = true;
    } else {
      input.seekg(static_cast<std::streamoff>(size), std::ios::cur);
    }
    if (size % 2 == 1) input.seekg(1, std::ios::cur);  // RIFF chunks are word aligned.
  }
  if (!has_fmt || !has_data) {
    *error = "WAV needs both fmt and data chunks";
    return false;
  }
  if (result->audio_format != 1 || result->sample_rate != 16000 || result->channels != 1 ||
      result->bits_per_sample != 16) {
    *error = "Expected PCM s16le, 16000 Hz, mono WAV";
    return false;
  }
  return true;
}

void PrintUsage() {
  std::cerr << "Usage:\n"
            << "  g1_audio_bridge --interface <iface> [--peer <IPv4>] --wav <16k-mono-s16le.wav>\n"
            << "  g1_audio_bridge --interface <iface> [--peer <IPv4>] --native-text <text> [--speaker-id 0|1]\n"
            << "  g1_audio_bridge --interface <iface> [--peer <IPv4>] --volume-up <1-100>\n";
}

}  // namespace

int main(int argc, char* argv[]) {
  std::string interface_name;
  std::string peer;
  std::string wav_path;
  std::string native_text;
  int speaker_id = 0;
  int volume_step = 0;
  for (int index = 1; index < argc; ++index) {
    const std::string arg = argv[index];
    if ((arg == "--interface" || arg == "--peer" || arg == "--wav" || arg == "--native-text" ||
         arg == "--speaker-id" || arg == "--volume-up") &&
        index + 1 >= argc) {
      PrintUsage();
      return 2;
    }
    if (arg == "--interface") interface_name = argv[++index];
    else if (arg == "--peer") peer = argv[++index];
    else if (arg == "--wav") wav_path = argv[++index];
    else if (arg == "--native-text") native_text = argv[++index];
    else if (arg == "--speaker-id") speaker_id = std::stoi(argv[++index]);
    else if (arg == "--volume-up") {
      const char* begin = argv[++index];
      const char* end = begin + std::strlen(begin);
      const auto result = std::from_chars(begin, end, volume_step);
      if (result.ec != std::errc{} || result.ptr != end || volume_step < 1 || volume_step > 100) {
        PrintUsage();
        return 2;
      }
    }
    else {
      PrintUsage();
      return 2;
    }
  }

  const int modes = !wav_path.empty() + !native_text.empty() + (volume_step > 0);
  if (interface_name.empty() || modes != 1 || speaker_id < 0 || speaker_id > 1) {
    PrintUsage();
    return 2;
  }

  // Audio only: this program never imports locomotion or motor-control clients.
  auto* factory = unitree::robot::ChannelFactory::Instance();
  if (peer.empty()) {
    factory->Init(0, interface_name);
  } else {
    in_addr peer_address{};
    if (inet_pton(AF_INET, peer.c_str(), &peer_address) != 1 ||
        interface_name.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.:-") !=
            std::string::npos) {
      std::cerr << "Invalid DDS peer address or interface\n";
      return 2;
    }
    // Numbered participants use predictable unicast ports through the WSL firewall.
    const std::string config =
        "<CycloneDDS><Domain Id=\"0\"><General><Interfaces><NetworkInterface name=\"" +
        interface_name + "\" multicast=\"true\"/></Interfaces></General>"
        "<Discovery><ParticipantIndex>auto</ParticipantIndex><MaxAutoParticipantIndex>10"
        "</MaxAutoParticipantIndex><Peers><Peer address=\"" + peer +
        "\"/></Peers></Discovery></Domain></CycloneDDS>";
    const unitree::common::JsonMap participant{{"DomainId", int32_t{0}}, {"Config", config}};
    factory->Init(unitree::common::JsonMap{{"Participant", participant}});
  }
  unitree::robot::g1::AudioClient client;
  client.Init();
  client.SetTimeout(10.0F);

  if (volume_step > 0) {
    uint8_t before{};
    if (const auto code = client.GetVolume(before); code != 0) {
      std::cerr << "GetVolume returned " << code << "\n";
      return 1;
    }
    if (before >= 100) {
      std::cout << "G1 volume is already " << static_cast<int>(before) << "/100\n";
      return 0;
    }
    const auto target = static_cast<uint8_t>(std::min(100, before + volume_step));
    if (const auto code = client.SetVolume(target); code != 0) {
      std::cerr << "SetVolume returned " << code << "\n";
      return 1;
    }
    uint8_t after{};
    if (const auto code = client.GetVolume(after); code != 0) {
      std::cerr << "Volume change accepted, but GetVolume returned " << code << "\n";
      return 1;
    }
    std::cout << "G1 volume: " << static_cast<int>(before) << " -> " << static_cast<int>(after) << "/100\n";
    return after == target ? 0 : 1;
  }

  if (!native_text.empty()) {
    const int32_t code = client.TtsMaker(native_text, speaker_id);
    std::cout << "TtsMaker returned " << code << "\n";
    return code == 0 ? 0 : 1;
  }

  WavData wav;
  std::string error;
  if (!ReadWav(wav_path, &wav, &error)) {
    std::cerr << "WAV validation failed: " << error << "\n";
    return 2;
  }

  const std::string stream_id = std::to_string(unitree::common::GetCurrentTimeMillisecond());
  using PlaybackClock = std::chrono::steady_clock;
  auto playback_end = PlaybackClock::now();
  for (std::size_t offset = 0; offset < wav.pcm.size(); offset += kChunkBytes) {
    std::this_thread::sleep_until(playback_end - kPlaybackLead);
    const std::size_t bytes = std::min(kChunkBytes, wav.pcm.size() - offset);
    std::vector<uint8_t> chunk(wav.pcm.begin() + static_cast<long>(offset),
                               wav.pcm.begin() + static_cast<long>(offset + bytes));
    const int32_t code = client.PlayStream(kAppName, stream_id, chunk);
    if (code != 0) {
      std::cerr << "PlayStream returned " << code << "\n";
      client.PlayStop(kAppName);
      return 1;
    }
    const auto duration = std::chrono::milliseconds(bytes * 1000 / kPcmBytesPerSecond);
    playback_end = std::max(playback_end, PlaybackClock::now()) + duration;
  }
  std::this_thread::sleep_until(playback_end + kPlaybackDrain);
  client.PlayStop(kAppName);
  std::cout << "Audio stream sent successfully\n";
  return 0;
}
