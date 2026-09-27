Set-Location "C:\Users\volob\Desktop\Ryzhuk OS"
& ".\.venv\Scripts\python.exe" "scripts\run_t011b_smoke.py" 2>&1 | Tee-Object -FilePath "data\model_lab\t011b_smoke_output.log"
