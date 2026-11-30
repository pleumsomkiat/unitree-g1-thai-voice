$ErrorActionPreference = 'Stop'

# Read UTF-8 from stdin and write only the WAV stream to stdout.
$reader = [System.IO.StreamReader]::new([Console]::OpenStandardInput(), [System.Text.Encoding]::UTF8)
try {
    $text = $reader.ReadToEnd()
} finally {
    $reader.Dispose()
}

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$synthType = [Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
$streamType = [Windows.Media.SpeechSynthesis.SpeechSynthesisStream,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
$voice = $synthType::AllVoices | Where-Object {
    $_.Language -eq 'th-TH' -and $_.DisplayName -eq 'Microsoft Pattara'
} | Select-Object -First 1
if (-not $voice) {
    throw 'The Microsoft Pattara Thai voice is not installed.'
}

$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and
    $_.GetParameters().Length -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
$synth = $synthType::new()
try {
    $synth.Voice = $voice
    $operation = $synth.SynthesizeTextToStreamAsync($text)
    $task = $asTask.MakeGenericMethod($streamType).Invoke($null, @($operation))
    $speech = $task.GetAwaiter().GetResult()
    try {
        if ($speech.Size -le 44) {
            throw 'Windows speech synthesis returned an empty WAV.'
        }
        $inputStream = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($speech.GetInputStreamAt(0))
        try {
            $inputStream.CopyTo([Console]::OpenStandardOutput())
        } finally {
            $inputStream.Dispose()
        }
    } finally {
        $speech.Dispose()
    }
} finally {
    $synth.Dispose()
}
