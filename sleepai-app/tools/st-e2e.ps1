# 보드 상태를 SSH로 바꾸고, 5초 뒤 SmartThings 기기 값을 읽어 비교한다.
param([string]$DeviceId = 'c5961376-7313-43f9-a83f-64ff23b9066d')

function Read-St {
    $s = smartthings devices:status $DeviceId -j | ConvertFrom-Json
    $m = $s.components.main
    $a = $s.components.alarm
    '{0,-12} {1,-14} {2,-10} {3}' -f $m.presenceSensor.presence.value, $m.sleepSensor.sleeping.value,
        $a.button.button.value, $a.button.button.timestamp
}

'{0,-14} {1,-12} {2,-14} {3,-10} {4}' -f 'board', 'presence', 'sleeping', 'button', 'button time'
foreach ($cmd in 'away', 'bed', 'sleep', 'alarm', 'error', 'bed', 'away') {
    ssh -o BatchMode=yes timesleep@172.30.1.92 "~/.local/bin/sleepai $cmd" | Out-Null
    Start-Sleep -Seconds 5
    '{0,-14} {1}' -f $cmd, (Read-St)
}
smartthings devices:health $DeviceId
