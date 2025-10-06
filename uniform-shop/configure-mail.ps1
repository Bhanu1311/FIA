param(
  [string]$Email,
  [string]$AppPassword
)

Write-Host "Configuring Gmail SMTP for OTP (Flask-Mail)" -ForegroundColor Cyan

if (-not $Email) {
  $Email = Read-Host -Prompt "Enter your Gmail address"
}

if (-not $AppPassword) {
  $secure = Read-Host -AsSecureString -Prompt "Enter your 16-character Gmail App Password"
  $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
  try {
    $AppPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
  } finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
  }
}

$envPath = Join-Path $PSScriptRoot ".env"

$content = @"
MAIL_SERVER=smtp.gmail.com
MAIL_PORT=587
MAIL_USE_TLS=1
MAIL_USE_SSL=0
MAIL_USERNAME=$Email
MAIL_PASSWORD=$AppPassword
MAIL_DEFAULT_SENDER=$Email
"@

Set-Content -Path $envPath -Value $content -NoNewline -Encoding UTF8

Write-Host "Wrote .env with Gmail settings at: $envPath" -ForegroundColor Green
Write-Host "Note: .env is git-ignored and stays local." -ForegroundColor Yellow
