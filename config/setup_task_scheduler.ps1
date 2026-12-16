# DAASTER Windows Task Scheduler Setup (10:00 AM & 6:00 PM)
# Run in an elevated PowerShell prompt if needed.

$PythonExe = "c:\Users\HP\Desktop\DAASTER\backend\venv\Scripts\python.exe"
$ScriptPath = "c:\Users\HP\Desktop\DAASTER\backend\run_daily_production.py"
$WorkDir = "c:\Users\HP\Desktop\DAASTER\backend"

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument $ScriptPath -WorkingDirectory $WorkDir

$TriggerMorning = New-ScheduledTaskTrigger -Daily -At "10:00AM"
$TriggerEvening = New-ScheduledTaskTrigger -Daily -At "6:00PM"

Register-ScheduledTask -TaskName "DAASTER_Daily_Morning" -Action $Action -Trigger $TriggerMorning -Description "DAASTER 10:00 AM daily video production" -Force
Register-ScheduledTask -TaskName "DAASTER_Daily_Evening" -Action $Action -Trigger $TriggerEvening -Description "DAASTER 6:00 PM daily video production" -Force

Write-Host "Registered DAASTER_Daily_Morning (10:00 AM) and DAASTER_Daily_Evening (6:00 PM)."
