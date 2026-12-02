---
etapa: construcao
data: 2026-12-02
veredito: ambar
criterio: "VPS provisionada e endurecida: SSH só por chave, sem root, firewall de rede e do sistema, atualizações automáticas"
evidencia: fichas/assistente-pessoal/04-decisoes/ADR-004-hospedagem-vps-atras-da-cloudflare.md
pendencia: "Confirmar o fail2ban ativo; migrar o DNS do huggs.tech para a Cloudflare e criar o túnel; decidir a troca de Boston para São Paulo"
prazo: 2026-12-09
dono: mantenedor
---
# Auditoria de construção: VPS

Conferido na própria VPS em 2026-12-02: Ubuntu 26.04.1 LTS x86_64, Python 3.14.4, Docker 29.1.3,
cloudflared 2026.11.2, `ufw` ativo, `PasswordAuthentication no` e `PermitRootLogin no`, login do usuário
`hugo` só por chave. No hPanel, o firewall `huggsos-somente-ssh` aceita só TCP 22 e descarta o resto. O
DNS de huggs.tech e huggsai.com.br aponta para a VPS. Âmbar porque o estado do fail2ban não apareceu na
conferência e o túnel ainda não existe.
