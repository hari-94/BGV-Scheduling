# The Housekeeping Dashboard's 5 AM e-mail, as an SSRS subscription owned by
# the account running this (docs/account-handover.md). Office network only.
#
#     powershell -ExecutionPolicy Bypass -File tools\handover\ssrs_subscription.ps1
#
# The server takes only the owner's own alias as recipient (TO=<username>);
# anything else is refused with "delivery error". Run it again and it says
# the subscription is already there.

$ErrorActionPreference = 'Stop'
$base = 'https://ssrsreports.grandtimber.com/Reports/api/v2.0'
$report = '/Operations/Housekeeping/Housekeeping Dashboard'
$me = "$env:USERDOMAIN\$env:USERNAME"

$mine = (Invoke-RestMethod -Uri "$base/Subscriptions" -UseDefaultCredentials -TimeoutSec 60).value |
    Where-Object { $_.Owner -eq $me -and $_.Report -eq $report }
if ($mine) { "already there: $($mine.Id) ($($mine.ScheduleDescription), last: $($mine.LastStatus))"; return }

$tomorrow = (Get-Date).Date.AddDays(1).AddHours(5).ToString('yyyy-MM-ddTHH:mm:ss') + (Get-Date -Format 'zzz')
$body = @{
    Owner = $me; IsDataDriven = $false; IsActive = $true; EventType = 'TimedSubscription'
    Description = 'BGV: Housekeeping Dashboard 5 AM e-mail'
    Report = $report
    Schedule = @{ Definition = @{ StartDateTime = $tomorrow; EndDateSpecified = $false
                                  Recurrence = @{ DailyRecurrence = @{ DaysInterval = 1 } } } }
    DeliveryExtension = 'Report Server Email'
    ExtensionSettings = @{ Extension = 'Report Server Email'; ParameterValues = @(
        @{Name='TO'; Value=$env:USERNAME}, @{Name='IncludeReport'; Value='True'},
        @{Name='RenderFormat'; Value='EXCELOPENXML'}, @{Name='Subject'; Value='@ReportName was executed at @ExecutionTime'},
        @{Name='IncludeLink'; Value='False'}, @{Name='Priority'; Value='NORMAL'}) }
    ParameterValues = @(@{Name='SiteID'; Value='8'}, @{Name='Cleans'; Value='Both'})
} | ConvertTo-Json -Depth 8
$r = Invoke-RestMethod -Method Post -Uri "$base/Subscriptions" -UseDefaultCredentials -ContentType 'application/json' -Body $body -TimeoutSec 60
"created: $($r.Id) -- daily 5 AM, to $env:USERNAME"
