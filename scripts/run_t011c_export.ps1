Set-Location "C:\Users\volob\Desktop\Ryzhuk OS"
.\.venv\Scripts\python.exe -m scripts.run_t011c_export *> data\model_lab\t011c_export_output.log 2>&1
"DONE" | Set-Content data\model_lab\t011c_export.flag
