param(
    [string]$ServiceUrl = $(if ($env:WATERMARKS_SERVICE_URL) { $env:WATERMARKS_SERVICE_URL } else { 'http://127.0.0.1:8765' }),
    [string]$Strategy = 'paraphrase@0.8'
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$runId = Get-Date -Format 'yyyy-MM-dd-HHmmss'
$auditRoot = Join-Path $repoRoot "docs\tesi\audit\remove-ai-marks-layer-b-$runId"
New-Item -ItemType Directory -Path $auditRoot -Force | Out-Null

$headers = @{}
if ($env:WATERMARKS_SERVER_API_KEY) {
    $headers.Authorization = "Bearer $($env:WATERMARKS_SERVER_API_KEY)"
}

$chapters = @(
    'docs\tesi\capitolo-01\capitolo-01-rag-fondamenti-applicazioni-implementazione.md',
    'docs\tesi\capitolo-02\capitolo-02-conoscenza-semantica-graphrag.md',
    'docs\tesi\capitolo-03\capitolo-03-agentic-rag-affidabilita-risposte.md',
    'docs\tesi\capitolo-04\capitolo-04-progettazione-implementazione.md'
)

function Get-Sha256([byte[]]$Bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($Bytes))).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Invoke-Wm([string]$Path, [object]$Payload, [int]$TimeoutSec = 600) {
    $body = $Payload | ConvertTo-Json -Depth 30 -Compress
    Invoke-RestMethod -Method Post -Uri "$ServiceUrl$Path" -Headers $headers -ContentType 'application/json' -Body $body -TimeoutSec $TimeoutSec
}

function ConvertTo-Upload([string]$Text, [string]$Name, [object]$Options = $null) {
    $item = [ordered]@{
        file = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Text))
        name = $Name
    }
    if ($null -ne $Options) { $item.options = $Options }
    return $item
}

function Test-ProseBlock([string]$Block) {
    $trimmed = $Block.Trim()
    if ($trimmed.Length -lt 120) { return $false }
    if ($trimmed -match '^(#|```|\||[-*+]\s|\d+[.)]\s|\[[0-9]+\]\s|!\[|<)') { return $false }
    if ($trimmed -match '(?m)^\s*(\||```|[-*+]\s)') { return $false }
    return $true
}

function Protect-Text([string]$Text) {
    $protected = [Collections.Generic.List[string]]::new()
    $pattern = '(?s)`[^`]+`|!\[[^\]]*\]\([^\)]+\)|\[[^\]]+\]\([^\)]+\)|https?://[^\s\)]+|\$[^$]+\$|\[[0-9][0-9,;\-–—\s]*\]|\b[A-Z]{2,}(?:/[A-Z0-9]+)*\b|\b[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+\b|\b[A-Za-z]+[A-Z][A-Za-z0-9]*\b|(?<!\w)[+-]?\d+(?:[.,]\d+)*(?:\s*%)?'
    $masked = [regex]::Replace($Text, $pattern, [Text.RegularExpressions.MatchEvaluator]{
        param($match)
        $index = $protected.Count
        $protected.Add($match.Value)
        return ('ZXQ{0:D4}QXZ' -f $index)
    })
    [pscustomobject]@{ Masked = $masked; Protected = @($protected) }
}

function Restore-Text([string]$Text, [string[]]$Protected) {
    $restored = $Text
    for ($i = 0; $i -lt $Protected.Count; $i++) {
        $token = 'ZXQ{0:D4}QXZ' -f $i
        $count = ([regex]::Matches($restored, [regex]::Escape($token))).Count
        if ($count -ne 1) { return [pscustomobject]@{ Ok = $false; Text = $null; Error = "placeholder_$i`_count_$count" } }
        $restored = $restored.Replace($token, $Protected[$i])
    }
    if ($restored -match 'ZXQ\d{4}QXZ') { return [pscustomobject]@{ Ok = $false; Text = $null; Error = 'unexpected_placeholder' } }
    [pscustomobject]@{ Ok = $true; Text = $restored; Error = $null }
}

$health = Invoke-RestMethod -Uri "$ServiceUrl/health" -Headers $headers -TimeoutSec 15
$capabilities = Invoke-RestMethod -Uri "$ServiceUrl/capabilities" -Headers $headers -TimeoutSec 15
$openapi = Invoke-RestMethod -Uri "$ServiceUrl/openapi.json" -Headers $headers -TimeoutSec 15
$preflight = [ordered]@{ health = $health; capabilities = $capabilities; openapi_version = $openapi.info.version; strategy = $Strategy }
$preflight | ConvertTo-Json -Depth 30 | Set-Content -LiteralPath (Join-Path $auditRoot 'preflight.json') -Encoding utf8

$chapterStates = @()
$allUnits = [Collections.Generic.List[object]]::new()
foreach ($relativePath in $chapters) {
    $sourcePath = Join-Path $repoRoot $relativePath
    $sourceBytes = [IO.File]::ReadAllBytes($sourcePath)
    $sourceText = [Text.Encoding]::UTF8.GetString($sourceBytes)
    $parts = [regex]::Split($sourceText, '((?:\r?\n){2,})')
    $chapterId = [IO.Path]::GetFileNameWithoutExtension($sourcePath)
    $prose = [Collections.Generic.List[string]]::new()
    for ($i = 0; $i -lt $parts.Count; $i += 2) {
        if (-not (Test-ProseBlock $parts[$i])) { continue }
        $protected = Protect-Text $parts[$i]
        $unitName = "$chapterId-p$('{0:D3}' -f ($prose.Count + 1)).txt"
        $unit = [pscustomobject]@{
            ChapterId = $chapterId
            PartIndex = $i
            Name = $unitName
            Original = $parts[$i]
            Masked = $protected.Masked
            Protected = $protected.Protected
            Status = 'pending'
            Rewritten = $null
            Error = $null
            ServiceReport = $null
        }
        $allUnits.Add($unit)
        $prose.Add($parts[$i])
    }
    $inspectPayload = ConvertTo-Upload $sourceText ([IO.Path]::GetFileName($sourcePath))
    $inspectBefore = Invoke-Wm '/inspect' $inspectPayload 180
    $inspectBefore | ConvertTo-Json -Depth 30 | Set-Content -LiteralPath (Join-Path $auditRoot "$chapterId-inspect-before.json") -Encoding utf8
    $beforeProse = $prose -join "`n`n"
    try {
        $detectBefore = Invoke-Wm '/detect' (ConvertTo-Upload $beforeProse "$chapterId-prosa-before.txt") 600
    } catch {
        $detectBefore = [ordered]@{ ok = $false; error = $_.Exception.Message }
    }
    $detectBefore | ConvertTo-Json -Depth 30 | Set-Content -LiteralPath (Join-Path $auditRoot "$chapterId-detect-before.json") -Encoding utf8
    $chapterStates += [pscustomobject]@{
        ChapterId = $chapterId
        RelativePath = $relativePath
        SourcePath = $sourcePath
        SourceBytes = $sourceBytes
        SourceText = $sourceText
        Parts = $parts
        SourceSha256 = Get-Sha256 $sourceBytes
        EligibleUnits = $prose.Count
        DetectBefore = $detectBefore
    }
}

$options = [ordered]@{ strategy = $Strategy; detect_before = $false; detect_after = $false }
for ($offset = 0; $offset -lt $allUnits.Count; $offset += 10) {
    $last = [Math]::Min($offset + 9, $allUnits.Count - 1)
    $batch = @($allUnits[$offset..$last])
    $files = @($batch | ForEach-Object { ConvertTo-Upload $_.Masked $_.Name $options })
    try {
        $response = Invoke-Wm '/clean/batch' ([ordered]@{ files = $files }) 1200
        $byName = @{}
        foreach ($result in $response.results) { $byName[$result.name] = $result }
        foreach ($unit in $batch) {
            $result = $byName[$unit.Name]
            if ($null -eq $result -or -not $result.ok) {
                $unit.Status = 'rejected'
                $unit.Error = if ($null -eq $result) { 'missing_batch_result' } else { $result.error }
                continue
            }
            $candidate = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($result.cleaned))
            $restored = Restore-Text $candidate $unit.Protected
            if (-not $restored.Ok) {
                $unit.Status = 'rejected'
                $unit.Error = $restored.Error
                continue
            }
            $ratio = if ($unit.Original.Length -eq 0) { 1.0 } else { $restored.Text.Length / $unit.Original.Length }
            if ($ratio -lt 0.65 -or $ratio -gt 1.50) {
                $unit.Status = 'rejected'
                $unit.Error = "length_ratio_$ratio"
                continue
            }
            $unit.Status = 'accepted'
            $unit.Rewritten = $restored.Text
            $unit.ServiceReport = $result.report
        }
    } catch {
        foreach ($unit in $batch) {
            $unit.Status = 'rejected'
            $unit.Error = "batch_error: $($_.Exception.Message)"
        }
    }
    Write-Host "Processed $($last + 1)/$($allUnits.Count) prose units"
}

$summaries = @()
foreach ($state in $chapterStates) {
    $chapterUnits = @($allUnits | Where-Object ChapterId -eq $state.ChapterId)
    foreach ($unit in $chapterUnits) {
        if ($unit.Status -eq 'accepted') { $state.Parts[$unit.PartIndex] = $unit.Rewritten }
    }
    $cleanedText = $state.Parts -join ''
    $outputPath = [IO.Path]::Combine([IO.Path]::GetDirectoryName($state.SourcePath), ([IO.Path]::GetFileNameWithoutExtension($state.SourcePath) + '.cleaned.md'))
    [IO.File]::WriteAllText($outputPath, $cleanedText, [Text.UTF8Encoding]::new($false))
    $cleanedBytes = [IO.File]::ReadAllBytes($outputPath)
    $afterProse = @($chapterUnits | ForEach-Object { if ($_.Status -eq 'accepted') { $_.Rewritten } else { $_.Original } }) -join "`n`n"
    try {
        $detectAfter = Invoke-Wm '/detect' (ConvertTo-Upload $afterProse "$($state.ChapterId)-prosa-after.txt") 600
    } catch {
        $detectAfter = [ordered]@{ ok = $false; error = $_.Exception.Message }
    }
    $detectAfter | ConvertTo-Json -Depth 30 | Set-Content -LiteralPath (Join-Path $auditRoot "$($state.ChapterId)-detect-after.json") -Encoding utf8
    $inspectAfter = Invoke-Wm '/inspect' (ConvertTo-Upload $cleanedText ([IO.Path]::GetFileName($outputPath))) 180
    $inspectAfter | ConvertTo-Json -Depth 30 | Set-Content -LiteralPath (Join-Path $auditRoot "$($state.ChapterId)-inspect-after.json") -Encoding utf8
    $unitReport = @($chapterUnits | ForEach-Object {
        [ordered]@{
            name = $_.Name
            status = $_.Status
            error = $_.Error
            original_sha256 = Get-Sha256 ([Text.Encoding]::UTF8.GetBytes($_.Original))
            output_sha256 = Get-Sha256 ([Text.Encoding]::UTF8.GetBytes($(if ($_.Status -eq 'accepted') { $_.Rewritten } else { $_.Original })))
            protected_spans = $_.Protected.Count
            service_report = $_.ServiceReport
        }
    })
    $chapterReport = [ordered]@{
        chapter = $state.RelativePath
        output = $outputPath.Substring($repoRoot.Length + 1)
        source_sha256 = $state.SourceSha256
        output_sha256 = Get-Sha256 $cleanedBytes
        strategy = $Strategy
        eligible_units = $state.EligibleUnits
        accepted_units = @($chapterUnits | Where-Object Status -eq 'accepted').Count
        rejected_units = @($chapterUnits | Where-Object Status -eq 'rejected').Count
        source_chars = $state.SourceText.Length
        output_chars = $cleanedText.Length
        detect_before = $state.DetectBefore
        detect_after = $detectAfter
        inspect_after = $inspectAfter
        units = $unitReport
    }
    $chapterReport | ConvertTo-Json -Depth 40 | Set-Content -LiteralPath (Join-Path $auditRoot "$($state.ChapterId)-report.json") -Encoding utf8
    $summaries += $chapterReport
}

$summary = [ordered]@{
    run_id = $runId
    generated_at = (Get-Date).ToString('o')
    service_url = $ServiceUrl
    service_version = $health.version
    backend = 'openai-compatible'
    strategy = $Strategy
    scope = 'Natural-language prose blocks in the four chapter Markdown sources; originals preserved; notes, DOCX, tables, code blocks, headings, lists, and bibliography entries excluded.'
    limitations = @(
        'Layer B is a best-effort statistical rewrite and cannot prove human authorship or absence of proprietary watermarks.',
        'MarkLLM results apply only to the configured KGW scheme, key, and tokenizer.',
        'Layer A, DOCX synchronization, image/audio/video marks, C2PA soft binding, secret-key detectors, and training backdoors are outside this run.'
    )
    chapters = @($summaries | ForEach-Object {
        [ordered]@{
            chapter = $_.chapter
            output = $_.output
            source_sha256 = $_.source_sha256
            output_sha256 = $_.output_sha256
            eligible_units = $_.eligible_units
            accepted_units = $_.accepted_units
            rejected_units = $_.rejected_units
        }
    })
}
$summary | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath (Join-Path $auditRoot 'summary.json') -Encoding utf8
Write-Host "AUDIT_ROOT=$auditRoot"
Write-Host ($summary | ConvertTo-Json -Depth 20)
