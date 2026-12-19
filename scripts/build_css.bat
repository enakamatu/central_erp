@echo off
rem Compila o Tailwind com o daisyUI. Nao precisa de Node.
cd /d "%~dp0.."
scripts\bin\tailwindcss.exe -i static\css\entrada.css -o static\css\app.css --minify
