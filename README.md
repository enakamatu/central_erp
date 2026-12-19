# Central ERP

Painel web para controlar e monitorar serviços do sistema operacional, como os do Protheus.
Funciona em intranet, sem acesso à internet: todas as bibliotecas de tela estão em `static/`.

## Instalação

Requer Python 3.12 ou superior. Todos os comandos são executados na pasta do projeto.

```
git clone https://github.com/enakamatu/central_erp.git
cd central_erp
python -m venv .venv
.venv\Scripts\activate            (Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            (Linux: cp .env.example .env)
```

1. No `.env`, preencha `SECRET_KEY` e `APP_BASE_URL`. Para os e-mails, preencha também os parâmetros `SMTP_*` e `MAIL_FROM`.
2. Em `config/services.json`, informe os serviços e os e-mails de alerta.
3. Crie o primeiro usuário: `flask criar-usuario`
4. Inicie: `python run.py`

O banco é criado na primeira execução. `APP_ENV=production` usa o Waitress; `development` usa o servidor do Flask.

## Serviços (`config/services.json`)

| Campo | Significado |
|---|---|
| `mailalert` | E-mails que recebem os alertas |
| `check_interval_min` | Intervalo entre verificações, em minutos |
| `action_timeout_sec` | Espera máxima por serviço em cada ação (opcional, padrão 60) |
| `services[].order` | Ordem de exibição e de execução, sem repetição |
| `services[].name` | Nome técnico do serviço (no Windows, o "Nome do serviço", não o "Nome de exibição") |
| `services[].description` | Texto exibido na tela |

Depois de alterar o arquivo, use "Recarregar configuração". Se ele estiver inválido, a configuração anterior continua valendo.

Comportamentos que vale conhecer:

- **Desabilitar** para o serviço antes de desabilitar.
- **Ativar** um serviço Desligado muda o tipo de início para Automático, mesmo que antes fosse Manual.
- O Windows recusa a parada de um serviço que tenha outros dependentes em execução. Use a ordem do JSON para parar os dependentes antes.
- A atualização automática da tela não conta como atividade: a sessão expira após `SESSION_TIMEOUT_MIN` sem uso.

## Permissão para controlar os serviços

Sem permissão, a ação falha com "acesso negado".

- **Windows:** execute com a conta Sistema Local ou com um administrador.
- **Linux:** execute como root ou libere o `systemctl` para o usuário da aplicação com uma regra do polkit.

## Execução como serviço

Execute uma única instância: as ações em andamento e o limite de tentativas de login ficam em memória.

**Windows (NSSM)**, em um terminal de administrador:

```
nssm install CentralERP "C:\central_erp\.venv\Scripts\python.exe" run.py
nssm set CentralERP AppDirectory "C:\central_erp"
nssm start CentralERP
```

**Linux (systemd)**, em `/etc/systemd/system/central-erp.service`:

```ini
[Unit]
Description=Central ERP
After=network.target

[Service]
WorkingDirectory=/opt/central_erp
ExecStart=/opt/central_erp/.venv/bin/python run.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Depois: `systemctl daemon-reload && systemctl enable --now central-erp`

## HTTPS

O recomendado é um proxy reverso na mesma máquina, com `HTTP_HOST=127.0.0.1`. Os cabeçalhos `X-Forwarded-*` só são aceitos quando o proxy conecta por `127.0.0.1`. Exemplo com Nginx:

```nginx
server {
    listen 443 ssl;
    server_name central.empresa.com.br;
    ssl_certificate     /etc/ssl/central.crt;
    ssl_certificate_key /etc/ssl/central.key;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $remote_addr;
    }
}
```

Sem proxy, use `HTTPS_ENABLED=true` com `SSL_CERT_PATH` e `SSL_KEY_PATH`. Nesse modo a aplicação usa o servidor do Werkzeug, porque o Waitress não oferece TLS.

## Logs

Em `logs/`, com rotação diária: `app.log` (30 dias) e `acoes.log` (365 dias), com data, usuário, serviço, ação e resultado.

## Build do CSS

O `static/css/app.css` já vem compilado. Recompile só depois de mudar templates ou `static/css/entrada.css`:

1. Baixe o CLI do [Tailwind 4.3.5](https://github.com/tailwindlabs/tailwindcss/releases/tag/v4.3.5) e salve como `scripts/bin/tailwindcss.exe` (Linux: `scripts/bin/tailwindcss`, com permissão de execução).
2. Execute `scripts\build_css.bat` ou `sh scripts/build_css.sh`.

## Testes

```
pip install -r requirements-dev.txt
python -m pytest
```

Os testes usam serviços simulados e não alteram nenhum serviço real.
