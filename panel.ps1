# Panel para manejar el vigilante sin ayuda. Se abre con panel.cmd
$repo = 'Thecarlos583/vigilante-entradas'

function Show-Estado {
    Write-Host "`nUltimas corridas (in_progress = esta revisando ahora):"
    gh run list -R $repo --limit 3
}

function Test-SinVpn {
    $vpn = Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' -and "$($_.InterfaceDescription) $($_.Name)" -match 'VPN|TAP|Wintun|WireGuard|Hotspot|Proton|Warp' }
    if ($vpn) { Write-Host "`nTienes la VPN encendida ($($vpn.Name -join ', ')). Apagala y vuelve a elegir esta opcion." -ForegroundColor Yellow; return }
    Write-Host "`nSin VPN. Probando cada servicio:"
    $sitios = [ordered]@{ 'ntfy' = 'https://ntfy.sh/'; 'Bark' = 'https://api.day.app/ping'; 'Telegram' = 'https://web.telegram.org/'; 'Ticketmundo' = 'https://conciertos.ticketmundo.com.ve/'; 'Rawayana' = 'https://www.rawayana.com/' }
    foreach ($s in $sitios.GetEnumerator()) {
        $codigo = curl.exe -s -o NUL -m 20 -w "%{http_code}" $s.Value
        if ($codigo -match '^[23]') { Write-Host "  OK      $($s.Key)" -ForegroundColor Green } else { Write-Host "  NO ABRE $($s.Key) ($codigo)" -ForegroundColor Red }
    }
}

while ($true) {
    Write-Host "`n===== Vigilante de entradas ====="
    Write-Host " 1. Ver si esta revisando"
    Write-Host " 2. Mandar una PRUEBA (suena en todos, tambien a tus amigos)"
    Write-Host " 3. Sumar un amigo a la alarma de Bark"
    Write-Host " 4. Comprobar que funciona sin VPN (en esta PC)"
    Write-Host " 5. APAGAR el vigilante (cuando ya compraste)"
    Write-Host " 6. ENCENDERLO otra vez"
    Write-Host " 0. Salir"
    switch (Read-Host 'Elige un numero') {
        '1' { Show-Estado }
        '2' { gh workflow run vigilar.yml -R $repo -f modo=prueba; Write-Host 'Enviada. Llega en un minuto.' }
        '3' { & (Join-Path $PSScriptRoot 'agregar_bark.ps1') }
        '4' { Test-SinVpn }
        '5' {
            if ((Read-Host 'Escribe SI para apagarlo') -eq 'SI') {
                gh workflow disable vigilar.yml -R $repo
                gh run list -R $repo --limit 10 --json databaseId,status | ConvertFrom-Json | ForEach-Object { $_ } | Where-Object { $_.status -ne 'completed' } | ForEach-Object { gh run cancel $_.databaseId -R $repo }
                Write-Host 'Apagado.'
            }
        }
        '6' { gh workflow enable vigilar.yml -R $repo; gh workflow run vigilar.yml -R $repo -f modo=vigilar; Write-Host 'Encendido.' }
        '0' { return }
    }
}
