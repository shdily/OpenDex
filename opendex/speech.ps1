# Fixed local worker. Each input line is data, never a PowerShell expression.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$culture = [Globalization.CultureInfo]::GetCultureInfo('zh-CN')
$voice = $null
$engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($culture)
$format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,16,1)
try {
    while ($null -ne ($line = [Console]::ReadLine())) {
        $req = ConvertFrom-Json -InputObject $line
        $mem = [IO.MemoryStream]::new()
        try {
            switch ($req.op) {
                'init' {
                    $grammar = [System.Speech.Recognition.GrammarBuilder]::new()
                    $grammar.Culture = $culture
                    $grammar.Append([System.Speech.Recognition.Choices]::new([string[]]$req.words))
                    $engine.LoadGrammar([System.Speech.Recognition.Grammar]::new($grammar))
                    $out = @{ready=$true}
                }
                'speak' {
                    if ($null -eq $voice) {
                        $voice = [System.Speech.Synthesis.SpeechSynthesizer]::new()
                        $voice.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::NotSet, [System.Speech.Synthesis.VoiceAge]::NotSet, 0, $culture)
                        $voice.Rate = 2
                    }
                    $voice.SetOutputToAudioStream($mem, $format)
                    $voice.Speak([string]$req.text)
                    $voice.SetOutputToNull()
                    $out = @{pcm=[Convert]::ToBase64String($mem.ToArray())}
                }
                'listen' {
                    $raw = [Convert]::FromBase64String($req.pcm)
                    $mem.Write($raw, 0, $raw.Length)
                    $mem.Write([byte[]]::new(16000), 0, 16000)
                    $mem.Position = 0
                    $engine.SetInputToAudioStream($mem,$format)
                    $r = $engine.Recognize()
                    $out = @{text=[string]$r.Text; confidence=[double]$r.Confidence}
                    $engine.SetInputToNull()
                }
                default { throw 'Unknown speech action' }
            }
            [Console]::WriteLine((ConvertTo-Json -InputObject $out -Compress))
        } finally {
            # Do not retain the previous utterance while waiting on stdin.
            if ($null -ne $raw) { [Array]::Clear($raw, 0, $raw.Length) }
            if ($mem.CanRead -and $mem.Length -gt 0) { [Array]::Clear($mem.GetBuffer(), 0, [int]$mem.Length) }
            $mem.Dispose()
            $raw = $r = $req = $line = $out = $null
        }
    }
} finally {
    if ($null -ne $voice) { $voice.Dispose() }
    $engine.Dispose()
}
