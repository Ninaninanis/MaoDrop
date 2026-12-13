# MaoDrop 🌿

Aplicativo desktop para Windows que baixa **vídeos, fotos e GIFs** direto para o seu PC a partir de links — sem depender de sites aleatórios cheios de anúncios — e inclui um **conversor completo de Vídeo para GIF** (com FFmpeg embutido).

## ✨ Recursos

- **Download de Vídeos, Fotos e GIFs**
  - **Twitter / X**: vídeos, fotos (incluindo posts com várias fotos) e GIFs (com conversão automática para `.gif` real).
  - **Facebook, Instagram, YouTube, TikTok, Reddit, Pinterest, Tenor, Giphy, Imgur, Bluesky, Twitch, Vimeo** e links diretos.
  - Escolha de qualidade (`Melhor`, `1080p`, `720p`, `480p`), **Só áudio (MP3)** ou **Salvar vídeo já como GIF**.
  - Suporte opcional a **Cookies do navegador** (Edge, Chrome, Firefox, Brave, Opera) para baixar conteúdos que exigem login.
- **Conversor Vídeo → GIF**
  - Arraste qualquer vídeo do PC (`.mp4`, `.mov`, `.webm`, `.mkv`, `.avi`) ou clique em **Virar GIF** em um vídeo baixado no próprio app.
  - Player integrado com recorte de início/fim, ajuste de tamanho, FPS, paleta de cores (FFmpeg 2-pass), velocidade, Reverso e Boomerang.
- **4 Temas Personalizáveis**
  - 🌿 **Maomao** (Verde — tema principal)
  - ✨ **Ninomae Ina'nis** (Roxo)
  - 💖 **Yuno** (Rosa)
  - 🩵 **Nangong** (Dark Menta & Coral)

## 📥 Como baixar e usar (Windows)

### Opção 1 — Pelo código do repositório (com Python 3.10+)
1. Clique no botão verde **`<> Code`** → **`Download ZIP`** e extraia a pasta no seu PC.
2. Dê um clique duplo em **`Instalar.bat`**.
3. Ele instala tudo automaticamente (incluindo o FFmpeg) e cria o **`MaoDrop.exe`**.
4. Depois da primeira vez, é só abrir direto pelo **`MaoDrop.exe`**!

### Opção 2 — Pela aba Releases (se disponível)
1. Baixe o arquivo `.zip` na aba **Releases** aqui do GitHub.
2. Extraia e abra o **`MaoDrop.exe`**.

## 📁 Estrutura do Projeto

- `desktop_app.py` — Janela nativa do Windows (`pywebview`) + servidor local.
- `server.py` — API local (`FastAPI`).
- `downloader.py` — Motor multi-site (`yt-dlp`, `gallery-dl`, FxTwitter e fallback direto/OpenGraph).
- `gif_converter.py` — Conversor Vídeo → GIF usando FFmpeg (`palettegen` + `paletteuse`).
- `static/` — Interface web local (HTML, CSS, JS e artes dos temas).
