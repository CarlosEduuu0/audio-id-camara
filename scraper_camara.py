# pip install playwright requests beautifulsoup4 && playwright install chromium
import csv
import re
import time
import argparse
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

BASE = "https://imagem.camara.leg.br/internet/audio/default.asp"
DT_INI, DT_FIM = "01/10/2025", "30/10/2025"
OUT = Path("audios_camara")
OUT.mkdir(exist_ok=True)
MAX_BLOCO = timedelta(hours=2, minutes=50)   # Limite do site por requisição é de 3h
LIMITE_PADRAO_AUDIOS = 10                     # Limite padrão de áudios a baixar para testes


def parse_h(s):
    """Converte '2025,10,1,9,16,28' em datetime."""
    return datetime(*map(int, s.split(",")))


def limpar_mascara(page):
    """Remove overlay/modal que bloqueia cliques na página da Câmara."""
    page.evaluate("""
        () => {
            document.querySelectorAll('#exposeMask').forEach(e => e.remove());
        }
    """)


def listar_eventos(page, dt_ini=DT_INI, dt_fim=DT_FIM):
    """Usa o Playwright para pesquisar e extrair a tabela de eventos do período."""
    print(f"Acessando {BASE} para buscar eventos de {dt_ini} a {dt_fim}...")
    page.goto(BASE)
    page.wait_for_load_state("networkidle")
    limpar_mascara(page)

    page.fill("#txtDt1", dt_ini)
    page.fill("#txtDt2", dt_fim)

    with page.expect_navigation():
        page.evaluate("document.querySelector('#image1').click()")

    page.wait_for_selector("#table-miolo")

    # DataTables pagina no cliente: exibe todas as linhas de uma vez
    try:
        page.evaluate("$('#table-miolo').DataTable().page.len(-1).draw()")
    except Exception:
        pass

    eventos = []
    for tr in page.query_selector_all("#table-miolo tbody tr"):
        a = tr.query_selector("a[href*='Resultado.asp']")
        if not a:
            continue
        tds = tr.query_selector_all("td")
        eventos.append({
            "codigo": tds[0].inner_text().strip(),
            "data": tds[1].inner_text().strip(),
            "descricao": a.inner_text().strip(),
            "local": tds[3].inner_text().strip(),
            "horario": tds[4].inner_text().strip(),
            "tem_audio": bool(tds[5].query_selector("input, img")) if len(tds) > 5 else True,
            "url": urljoin(page.url, a.get_attribute("href")),
        })
    return eventos


def blocos(horarios):
    """
    Retorna lista de tuplas (idx_inicio, idx_fim) com no máx. MAX_BLOCO (2h50) cada,
    respeitando o limite de 3 horas por requisição imposto pelo sistema da Câmara.
    """
    if not horarios:
        return []
    if len(horarios) == 1:
        return [(0, 0)]

    ts = [parse_h(h) for h in horarios]
    res, i = [], 0
    while i < len(ts) - 1:
        j = i
        while j + 1 < len(ts) and ts[j + 1] - ts[i] <= MAX_BLOCO:
            j += 1
        if j == i:
            j = i + 1
        res.append((i, j))
        i = j
    return res


def obter_horarios_evento(session, url_evento):
    """Extrai os timestamps (horario) dos trechos do evento a partir da página Resultado.asp."""
    resp = session.get(url_evento, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    inputs = soup.find_all("input", attrs={"item-roteiro": True})
    horarios = [inp.get("horario") for inp in inputs if inp.get("horario")]
    return horarios


def obter_url_mp3(session, cod_gravacao, hr_inicio, hr_fim, desc_evento):
    """
    Chama copiaaudio.asp para solicitar ao servidor da Câmara a geração do arquivo de áudio
    e extrai o link direto para o .mp3 gerado.
    """
    copia_url = "https://imagem.camara.leg.br/internet/audio/copiaaudio.asp"
    params = {
        "codGravacao": cod_gravacao,
        "hrInicio": hr_inicio,
        "hrFim": hr_fim,
        "descEvento": desc_evento[:50]
    }
    resp = session.get(copia_url, params=params, timeout=60)
    resp.raise_for_status()

    m = re.search(r'href=["\']([^"\']+\.mp3)["\']', resp.text, re.IGNORECASE)
    if m:
        return urljoin(copia_url, m.group(1))
    return None


def baixar_arquivo(session, url, destino):
    """Baixa o arquivo em blocos exibindo progresso em tempo real e gravando de forma segura."""
    temp_file = destino.with_suffix(".mp3.tmp")
    try:
        with session.get(url, stream=True, timeout=120) as r:
            r.raise_for_status()
            total_size = int(r.headers.get("content-length", 0))
            downloaded = 0
            with open(temp_file, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 512):
                    if chunk:
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total_size > 0:
                            pct = (downloaded / total_size) * 100
                            mb_down = downloaded / (1024 * 1024)
                            mb_total = total_size / (1024 * 1024)
                            print(f"\r     Baixando: {mb_down:.1f}/{mb_total:.1f} MB ({pct:.1f}%)", end="", flush=True)
            print()
        temp_file.replace(destino)
        return True
    finally:
        if temp_file.exists():
            temp_file.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser(description="Scraper de Áudios das Sessões e Reuniões da Câmara dos Deputados")
    ap.add_argument("--limit", type=int, default=LIMITE_PADRAO_AUDIOS,
                    help=f"Quantidade máxima de arquivos de áudio para baixar (padrão: {LIMITE_PADRAO_AUDIOS}, use 0 para baixar todos)")
    ap.add_argument("--relistar", action="store_true",
                    help="Força nova busca no site via Playwright mesmo se 'eventos.csv' já existir")
    ap.add_argument("--force", action="store_true",
                    help="Baixa novamente áudios que já existem localmente")
    ap.add_argument("--headless", action="store_true", default=True,
                    help="Executa o navegador em modo headless ao listar eventos (padrão: True)")
    ap.add_argument("--no-headless", action="store_false", dest="headless",
                    help="Abre a janela gráfica do navegador ao listar eventos")
    ap.add_argument("--dt-ini", type=str, default=DT_INI, help=f"Data inicial (DD/MM/AAAA), padrão: {DT_INI}")
    ap.add_argument("--dt-fim", type=str, default=DT_FIM, help=f"Data final (DD/MM/AAAA), padrão: {DT_FIM}")
    args = ap.parse_args()

    csv_path = OUT / "eventos.csv"

    # Se já temos o CSV de eventos e o usuário não pediu para relistar, usamos o arquivo existente
    if csv_path.exists() and not args.relistar:
        print(f"Carregando eventos existentes de {csv_path} (use --relistar para atualizar do site)...")
        with open(csv_path, "r", encoding="utf-8") as f:
            eventos = list(csv.DictReader(f))
        print(f"{len(eventos)} eventos carregados do CSV.")
    else:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=args.headless)
            context = browser.new_context()
            page = context.new_page()
            eventos = listar_eventos(page, dt_ini=args.dt_ini, dt_fim=args.dt_fim)
            browser.close()

        print(f"{len(eventos)} eventos encontrados.")
        if not eventos:
            print("Nenhum evento encontrado no período especificado.")
            return

        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=eventos[0].keys())
            w.writeheader()
            w.writerows(eventos)
        print(f"Lista de eventos salva em {csv_path}")

    # Configuração de limites
    limite = args.limit if (args.limit and args.limit > 0) else None
    if limite:
        print(f"\n>> Limite ativo: o script irá parar após baixar {limite} arquivo(s) de áudio (use --limit 0 para sem limite).\n")
    else:
        print("\n>> Executando sem limite: todos os áudios disponíveis serão baixados.\n")

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    })

    total_audios_baixados = 0
    limite_atingido = False

    for k, ev in enumerate(eventos, 1):
        if limite_atingido:
            break

        print(f"[{k}/{len(eventos)}] Evento {ev['codigo']} - {ev['descricao']} ({ev['data']})")

        try:
            horarios = obter_horarios_evento(session, ev["url"])
            if not horarios:
                print("   Nenhum trecho de áudio registrado para este evento.")
                continue

            intervalos = blocos(horarios)
            for n, (i, j) in enumerate(intervalos, 1):
                destino = OUT / f"{ev['codigo']}_{ev['data'].replace('/', '-')}_parte{n}.mp3"

                if destino.exists() and not args.force:
                    print(f"   [Parte {n}/{len(intervalos)}] Já existe: {destino.name} (pulando)")
                    continue

                print(f"   [Parte {n}/{len(intervalos)}] Solicitando áudio ao servidor da Câmara...")
                mp3_url = obter_url_mp3(session, ev["codigo"], horarios[i], horarios[j], ev["descricao"])

                if not mp3_url:
                    print(f"   [Parte {n}/{len(intervalos)}] AVISO: O servidor não gerou link de áudio.")
                    continue

                sucesso = baixar_arquivo(session, mp3_url, destino)
                if sucesso:
                    total_audios_baixados += 1
                    status_limite = f"/{limite}" if limite else ""
                    print(f"   [Parte {n}/{len(intervalos)}] Salvo: {destino.name} (Total baixados: {total_audios_baixados}{status_limite})")

                time.sleep(1)

                if limite and total_audios_baixados >= limite:
                    print(f"\n>> Limite de {limite} arquivo(s) de áudio atingido com sucesso!")
                    limite_atingido = True
                    break

        except Exception as e:
            print(f"   ERRO ao processar evento {ev['codigo']}: {e}")

        time.sleep(1)

    print(f"\nProcessamento concluído: {total_audios_baixados} novo(s) áudio(s) baixado(s).")


if __name__ == "__main__":
    main()