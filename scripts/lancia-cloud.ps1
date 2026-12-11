# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File scripts/lancia-cloud.ps1 <incarico.md>
# Apre una finestra nuova (claude --cloud vuole un terminale).
# L'incarico non deve avere virgolette doppie. Dopo il lancio si verifica con ListAgents che l'agente sia partito.
param([Parameter(Mandatory)][string]$Incarico, [switch]$Figlia)
if (-not $Figlia) {
  $f = (Resolve-Path $Incarico).Path
  if ((Get-Content -Raw -Encoding utf8 $f).Contains('"')) { Write-Output 'Incarico con virgolette doppie: toglile.'; exit 1 }
  $w = Start-Process powershell -PassThru -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" `"$f`" -Figlia"
  $ok = $w.WaitForExit(90000)
  Write-Output "finito=$ok codice=$($w.ExitCode)"; exit
}
Set-Location (Split-Path -Parent $PSScriptRoot)
claude --cloud (Get-Content -Raw -Encoding utf8 $Incarico)
