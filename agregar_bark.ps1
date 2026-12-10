# Suma el iPhone de un amigo a la alarma de Bark. Las claves quedan en secretos, nunca en el repo.
$archivo = "$env:USERPROFILE\secretos\bark-vigilante.txt"
$entrada = (Read-Host 'Pega la clave o el enlace de Bark de tu amigo y pulsa Enter').Trim()
if ($entrada -match 'api\.day\.app/([A-Za-z0-9]{15,40})') { $clave = $Matches[1] }
elseif ($entrada -match '^[A-Za-z0-9]{15,40}$') { $clave = $entrada }
else { Write-Host 'Eso no parece una clave de Bark. No se cambio nada.'; return }

$claves = @((Get-Content $archivo -Raw) -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
if ($claves -ccontains $clave) { Write-Host 'Esa clave ya estaba.'; return }
$todas = ($claves + $clave) -join ','
$todas | gh secret set BARK_KEY -R Thecarlos583/vigilante-entradas
if ($LASTEXITCODE -ne 0) { Write-Host 'GitHub no respondio. Intentalo otra vez.'; return }
Set-Content -Path $archivo -Value $todas -NoNewline -Encoding Ascii
Write-Host "Listo: $($claves.Count + 1) telefonos con alarma. Queda activo en menos de una hora."
