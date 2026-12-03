#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# app.py — Polyglot (reestruturado: aba Jogo padrão + aba Personalizado + modo Fácil/Médio)
from flask import Flask, render_template, jsonify, request, send_file
from google.oauth2 import service_account
from googleapiclient.discovery import build
from gtts import gTTS
import re
import random
import os
import json
import hashlib
from datetime import datetime, timedelta
import time
import tempfile
from io import BytesIO
import traceback
import logging
from collections import defaultdict
from statistics import variance
import unicodedata

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

SCOPES = ['https://www.googleapis.com/auth/spreadsheets']
PLANILHA_ID = "1sylaeeRrasgeqh0VCScPKZyX67JBxZlI9QUkB8LpBmU"
RANKING_SHEET_NAME = "Ranking"
JOGADORES_SHEET_NAME = "Jogadores"
PROGRESSO_SHEET_NAME = "Progresso"
SESSOES_SHEET_NAME = "Sessoes"
SHEET_NAME = "Teste"
ORIGINAL_SHEET = "Limpa"
HISTORIAS_SHEET = "historias"

cache = {"itens": [], "topicos": [], "idiomas": [], "aulas": [], "ultima_atualizacao": None}
cache_analise_coletiva = {"dados": None, "timestamp": None}

IDIOMAS_RECONHECIDOS = {
    "espanhol", "español", "spanish",
    "inglês", "ingles", "english",
    "francês", "frances", "french",
    "alemão", "alemao", "german",
    "italiano", "italian",
    "russo", "russian",
    "árabe", "arabe", "arabic",
    "indiano", "hindi", "हिन्दी",
    "chinês", "chines", "chinese",
    "japonês", "japones", "japanese",
    "grego", "greek",
    "turco", "turkish",
    "holandes", "holandês", "dutch",
    "iraniano", "persian", "farsi", "persa",
    "guarani", "guaraní",
    "indonesio", "indonésio", "indonesian",
    "vietnamita", "vietnamese",
    "urdu", "urdū",
    "swahili",
    "hausa", "hauçá", "hauça",
    "iorubá", "ioruba", "yoruba",
    "bengalês", "bengali",
    "coreano", "korean"
}

LANG_MAP = {
    'português': 'pt', 'portugues': 'pt',
    'inglês': 'en', 'ingles': 'en', 'english': 'en',
    'espanhol': 'es', 'español': 'es', 'spanish': 'es',
    'francês': 'fr', 'frances': 'fr', 'french': 'fr',
    'alemão': 'de', 'alemao': 'de', 'german': 'de',
    'italiano': 'it', 'italian': 'it',
    'russo': 'ru', 'russian': 'ru',
    'árabe': 'ar', 'arabe': 'ar', 'arabic': 'ar',
    'hindi': 'hi', 'indiano': 'hi',
    'chinês': 'zh-CN', 'chines': 'zh-CN', 'chinese': 'zh-CN',
    'japonês': 'ja', 'japones': 'ja', 'japanese': 'ja',
    'grego': 'el', 'greek': 'el',
    'turco': 'tr', 'turkish': 'tr',
    'holandês': 'nl', 'holandes': 'nl', 'dutch': 'nl',
    'iraniano': 'fa', 'persian': 'fa', 'farsi': 'fa', 'persa': 'fa',
    'guarani': 'gn', 'guaraní': 'gn',
    'indonésio': 'id', 'indonesio': 'id', 'indonesian': 'id',
    'vietnamita': 'vi', 'vietnamese': 'vi',
    'urdu': 'ur',
    'swahili': 'sw',
    'hauçá': 'ha', 'hausa': 'ha',
    'iorubá': 'yo', 'yoruba': 'yo', 'ioruba': 'yo',
    'bengalês': 'bn', 'bengali': 'bn',
    'coreano': 'ko', 'korean': 'ko'
}

IDIOMAS_PROBLEMATICOS = {
    'fa': ['ar', 'ur'],
    'gn': ['es', 'pt'],
    'ha': ['en', 'fr'],
    'yo': ['en'],
}

# Idiomas não-ocidentais → teclado virtual por padrão
IDIOMAS_NAO_OCIDENTAIS = {
    'russo', 'árabe', 'arabe', 'hindi', 'indiano', 'chinês', 'chines',
    'japonês', 'japones', 'coreano', 'grego', 'bengalês', 'bengali',
    'iraniano', 'urdu', 'hindi'
}



def normalizar_idioma(nome):
    if not nome:
        return ''
    nfkd = unicodedata.normalize('NFKD', nome.lower())
    return ''.join(c for c in nfkd if not unicodedata.combining(c))


def get_credentials():
    """Lê credenciais do ambiente (Vercel) ou do arquivo local."""
    creds_json = os.environ.get("GOOGLE_CREDENTIALS_JSON")
    if creds_json:
        try:
            info = json.loads(creds_json)
            return service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
        except Exception as e:
            logger.error(f"Erro ao parsear GOOGLE_CREDENTIALS_JSON: {e}")
            raise
    return service_account.Credentials.from_service_account_file("credentials.json", scopes=SCOPES)


def get_sheets_service():
    try:
        creds = get_credentials()
        return build('sheets', 'v4', credentials=creds, cache_discovery=False)
    except Exception as e:
        logger.error(f"Erro autenticação: {e}")
        return None


def carregar_planilha(planilha_id, range_name="Limpa!A:Z"):
    service = get_sheets_service()
    if not service:
        return None
    try:
        result = service.spreadsheets().values().get(spreadsheetId=planilha_id, range=range_name).execute()
        return result.get('values', [])
    except Exception as e:
        logger.error(f"Erro leitura: {e}")
        return None


# ==================== CLASSIFICAÇÃO DE DIFICULDADE ====================
def classificar_dificuldade_item(topico: str) -> str:
    """
    Regra: se o nome do tópico contém 'fácil' (com ou sem acento, case-insensitive),
    o item é 'facil'. Caso contrário, 'dificil' (que na UI chamamos de 'Médio').
    """
    if not topico:
        return 'dificil'
    t = topico.lower()
    t_norm = unicodedata.normalize('NFKD', t).encode('ASCII', 'ignore').decode('ASCII')
    return 'facil' if 'facil' in t_norm else 'dificil'


# ==================== EXTRAÇÃO / PROCESSAMENTO (aba Limpa) ====================
def extrair_hyperlink(valor):
    if not valor or not isinstance(valor, str):
        return None
    valor = valor.strip()
    if valor.upper().startswith("=HYPERLINK"):
        match = re.search(r'=HYPERLINK\s*\(\s*"([^"]+)"\s*[;,]\s*"[^"]*"', valor, re.IGNORECASE)
        if match:
            return match.group(1)
    return None


def extrair_alternativas(texto):
    if not texto:
        return []
    texto = str(texto)
    if texto.upper().startswith("=HYPERLINK"):
        match = re.search(r';\s*"([^"]+)"', texto) or re.search(r',\s*"([^"]+)"', texto)
        if match:
            texto = match.group(1)
    texto = re.sub(r'[🔊📢🎵]', '', texto)
    separadores = [' / ', ' | ', ', ', '; ', '/', '|', ',']
    for sep in separadores:
        if sep in texto:
            partes = [p.strip() for p in texto.split(sep) if p.strip()]
            if partes:
                partes = [re.sub(r'[()"\'`]', '', p) for p in partes]
                return partes
    texto_limpo = re.sub(r'[()"\'`]', '', texto).strip()
    return [texto_limpo] if texto_limpo else []


def extrair_texto_e_transliteracoes(texto):
    if not texto:
        return "", []
    texto = str(texto)
    if texto.upper().startswith("=HYPERLINK"):
        match = re.search(r';\s*"([^"]+)"', texto) or re.search(r',\s*"([^"]+)"', texto)
        if match:
            texto = match.group(1)
    texto = re.sub(r'[🔊📢🎵]', '', texto)
    match_paren = re.search(r'\(([^()]+)\)', texto)
    if match_paren:
        dentro = match_paren.group(1).strip()
        fora = re.sub(r'\s*\([^()]*\)', '', texto).strip()
        if not dentro:
            dentro = fora
            fora = ""
        dentro = re.sub(r'["\'`]', '', dentro)
        fora = re.sub(r'["\'`]', '', fora)
        alternativas = [fora] if fora else []
        return dentro, alternativas
    texto_limpo = re.sub(r'["\'`]', '', texto).strip()
    return texto_limpo, []


def extrair_texto_audio(valor):
    if not valor:
        return ""
    valor = str(valor)
    if valor.upper().startswith("=HYPERLINK"):
        match = re.search(r';\s*"([^"]+)"', valor) or re.search(r',\s*"([^"]+)"', valor)
        if match:
            valor = match.group(1)
    valor = re.sub(r'[🔊📢🎵]', '', valor)
    match = re.search(r'^([^(]+)', valor)
    if match:
        return match.group(1).strip()
    return valor.strip()


def processar_dados(dados):
    if not dados or len(dados) < 2:
        return [], [], []

    cabecalho = dados[0]
    logger.info(f"Cabeçalho da aba 'Limpa': {cabecalho}")

    colunas_idiomas = []
    idiomas_mapeados = []
    for idx in range(3, len(cabecalho)):
        celula = str(cabecalho[idx]).strip().lower()
        celula_norm = unicodedata.normalize('NFKD', celula).encode('ASCII', 'ignore').decode('ASCII')
        idioma_encontrado = None
        for idi in IDIOMAS_RECONHECIDOS:
            if idi in celula_norm or celula_norm in idi:
                idioma_encontrado = idi
                break
        if idioma_encontrado:
            colunas_idiomas.append(idx)
            idiomas_mapeados.append(idioma_encontrado)
        else:
            break

    if not colunas_idiomas:
        logger.error("Nenhuma coluna de idioma encontrada!")
        return [], [], []

    col_frase_pt = None
    for idx in range(colunas_idiomas[-1] + 1, len(cabecalho)):
        celula = str(cabecalho[idx]).strip().lower()
        if "frase" in celula or "pt" in celula:
            col_frase_pt = idx
            break
    if col_frase_pt is None:
        col_frase_pt = colunas_idiomas[-1] + 1

    col_frases_trad = [col_frase_pt + 1 + i for i in range(len(idiomas_mapeados))]
    COL_PALAVRA_PT = 2

    itens = []
    topicos_set = set()
    topico_completo_atual = None

    for i in range(1, len(dados)):
        linha = dados[i]
        if len(linha) < 3:
            continue

        valor_c = str(linha[COL_PALAVRA_PT]).strip() if len(linha) > COL_PALAVRA_PT else ""
        if not valor_c:
            continue

        match_num = re.match(r'^(\d+(?:\.\d+)*)', valor_c)
        if match_num:
            topico_num = match_num.group(1)
            titulo = valor_c[len(topico_num):].strip()
            titulo = re.sub(r'^[\s\-–—]+', '', titulo)
            topico_completo = f"{topico_num}. {titulo}" if titulo else topico_num
            topicos_set.add(topico_completo)
            topico_completo_atual = topico_completo
            continue

        if topico_completo_atual is None:
            continue

        palavra_pt = re.sub(r'\s*\([^)]*\)', '', valor_c).strip()

        frase_pt_raw = ""
        tem_frase_real = False
        if len(linha) > col_frase_pt:
            frase_pt_raw = linha[col_frase_pt]
            if frase_pt_raw:
                frase_pt_raw = str(frase_pt_raw).strip()
                if len(frase_pt_raw) >= 3 and re.sub(r'[🔊📢🎵\s]', '', frase_pt_raw):
                    tem_frase_real = True
                    frase_pt = re.sub(r'\s*\([^)]*\)', '', frase_pt_raw).strip()

        dificuldade = classificar_dificuldade_item(topico_completo_atual)

        for j, idx_trad in enumerate(colunas_idiomas):
            if idx_trad >= len(linha):
                continue
            traducao = linha[idx_trad]
            if not traducao:
                continue
            traducao_texto = str(traducao).strip()
            if traducao_texto.isdigit():
                continue

            texto_original, alternativas_translit = extrair_texto_e_transliteracoes(traducao_texto)
            if not texto_original:
                continue

            alternativas_adicionais = extrair_alternativas(traducao_texto)
            todas_alternativas = [texto_original]
            todas_alternativas.extend(alternativas_translit)
            todas_alternativas.extend(alternativas_adicionais)
            todas_alternativas = list(dict.fromkeys(todas_alternativas))

            audio_raw = extrair_texto_audio(traducao_texto) or texto_original

            itens.append({
                "tipo": "palavra",
                "idioma": idiomas_mapeados[j],
                "pt": palavra_pt,
                "estrangeiro": texto_original,
                "estrangeiro_raw": traducao_texto,
                "alternativas": todas_alternativas,
                "topico": topico_completo_atual,
                "dificuldade": dificuldade,
                "audio_url": extrair_hyperlink(traducao),
                "audio_text_raw": audio_raw,
            })

        if tem_frase_real:
            for j, idx_frase in enumerate(col_frases_trad):
                if idx_frase >= len(linha):
                    continue
                traducao = linha[idx_frase]
                if not traducao:
                    continue
                traducao_texto = str(traducao).strip()
                if traducao_texto.isdigit():
                    continue

                texto_original, alternativas_translit = extrair_texto_e_transliteracoes(traducao_texto)
                if not texto_original:
                    continue

                alternativas_adicionais = extrair_alternativas(traducao_texto)
                todas_alternativas = [texto_original]
                todas_alternativas.extend(alternativas_translit)
                todas_alternativas.extend(alternativas_adicionais)
                todas_alternativas = list(dict.fromkeys(todas_alternativas))

                audio_raw = extrair_texto_audio(traducao_texto) or texto_original

                itens.append({
                    "tipo": "frase",
                    "idioma": idiomas_mapeados[j],
                    "pt": frase_pt,
                    "estrangeiro": texto_original,
                    "estrangeiro_raw": traducao_texto,
                    "alternativas": todas_alternativas,
                    "topico": topico_completo_atual,
                    "dificuldade": dificuldade,
                    "audio_url": extrair_hyperlink(traducao),
                    "audio_text_raw": audio_raw,
                })

    topicos_ordenados = sorted(
        topicos_set,
        key=lambda x: [int(part) for part in re.findall(r'\d+', x)] if re.findall(r'\d+', x) else [0]
    )
    idiomas_unicos = sorted(set(item["idioma"] for item in itens))
    logger.info(f"Idiomas únicos: {idiomas_unicos} | Total itens: {len(itens)}")
    return itens, topicos_ordenados, idiomas_unicos


# ==================== PROCESSAMENTO DE AULAS (aba Teste) ====================
def processar_aulas_teste(dados):
    if not dados or len(dados) < 2:
        return []

    cabecalho = dados[0]
    colunas_texto = {}
    for idx, nome_coluna in enumerate(cabecalho):
        nome_clean = str(nome_coluna).strip().lower()
        if not nome_clean:
            continue
        for idioma, sigla in LANG_MAP.items():
            idioma_norm = normalizar_idioma(idioma)
            if (nome_clean == f"texto_{sigla}" or nome_clean == sigla or
                nome_clean == idioma_norm or nome_clean.startswith(idioma_norm)):
                colunas_texto[idioma_norm] = idx
                break

    col_nivel = None
    col_idioma_explicito = None
    for i, nome in enumerate(cabecalho):
        nome_clean = str(nome).strip().lower()
        if nome_clean in ('nivel', 'nível'):
            col_nivel = i
        elif nome_clean == 'idioma':
            col_idioma_explicito = i
    if col_nivel is None and len(cabecalho) > 0:
        col_nivel = 0

    sigla_para_nome = {}
    for idioma, sigla in LANG_MAP.items():
        nome_norm = normalizar_idioma(idioma)
        sigla_para_nome[sigla] = nome_norm
        sigla_para_nome[sigla.upper()] = nome_norm
        sigla_para_nome[sigla.lower()] = nome_norm

    col_idx = {}
    for i, nome in enumerate(cabecalho):
        nome_clean = nome.lower().strip()
        if 'licao_titulo' in nome_clean or 'lição_título' in nome_clean or 'titulo_licao' in nome_clean:
            col_idx['licao_titulo'] = i
        elif 'secao' in nome_clean or 'seção' in nome_clean:
            col_idx['secao'] = i
        elif 'ordem' in nome_clean:
            col_idx['ordem'] = i
        elif 'texto_pt' in nome_clean:
            col_idx['texto_pt'] = i
        elif 'pergunta' in nome_clean:
            col_idx['pergunta'] = i
        elif 'resposta' in nome_clean:
            col_idx['resposta'] = i
        elif nome_clean in ('type', 'tipo'):
            col_idx['type'] = i
        elif 'alternativas' in nome_clean:
            col_idx['alternativas'] = i
        elif 'audio' in nome_clean:
            col_idx['audio'] = i
        elif 'duracao' in nome_clean:
            col_idx['duracao'] = i

    if 'licao_titulo' not in col_idx or 'texto_pt' not in col_idx:
        logger.error("Colunas obrigatórias ausentes na aba Teste")
        return []

    aulas_dict = {}
    aula_por_titulo = {}
    contador_por_nivel = defaultdict(int)

    for row in dados[1:]:
        if len(row) <= col_idx['licao_titulo']:
            continue
        titulo_licao = str(row[col_idx['licao_titulo']]).strip()
        if not titulo_licao:
            continue

        nivel_aula = 'A1'
        if col_nivel is not None and len(row) > col_nivel:
            valor_nivel = str(row[col_nivel]).strip().upper()
            if valor_nivel in ['A1', 'A2', 'B1', 'B2', 'C1', 'C2']:
                nivel_aula = valor_nivel

        if titulo_licao not in aula_por_titulo:
            contador_por_nivel[nivel_aula] += 1
            aula_id = f"{nivel_aula}_{contador_por_nivel[nivel_aula]:02d}"
            aula_por_titulo[titulo_licao] = aula_id
        else:
            aula_id = aula_por_titulo[titulo_licao]

        if aula_id not in aulas_dict:
            aulas_dict[aula_id] = {
                'id': aula_id, 'nivel': nivel_aula, 'idioma_meta': '',
                'familia': 'Indo-Europeia', 'titulo': titulo_licao, 'secoes_ordenadas': []
            }

        nome_secao = 'vocabulario'
        if 'secao' in col_idx and len(row) > col_idx['secao'] and row[col_idx['secao']]:
            nome_secao = str(row[col_idx['secao']]).strip() or 'vocabulario'

        tipo_secao = 'vocabulario'
        if 'type' in col_idx and len(row) > col_idx['type'] and row[col_idx['type']]:
            tipo_raw = str(row[col_idx['type']]).lower()
            if 'apresentacao' in tipo_raw:
                tipo_secao = 'apresentacao'
            elif 'gramatica' in tipo_raw:
                tipo_secao = 'gramatica'
            elif 'dialogo' in tipo_raw:
                tipo_secao = 'dialogo'
            elif 'quiz' in tipo_raw or 'multiple_choice' in tipo_raw or 'typing' in tipo_raw:
                tipo_secao = 'quiz'

        secao_existente = None
        for sec in aulas_dict[aula_id]['secoes_ordenadas']:
            if sec.get('nome') == nome_secao:
                secao_existente = sec
                break

        if not secao_existente:
            secao_existente = {
                'nome': nome_secao, 'tipo': tipo_secao, 'itens': [],
                'audio': False, 'duracao': 2, 'texto_pt': '', 'texto_alvo': ''
            }
            aulas_dict[aula_id]['secoes_ordenadas'].append(secao_existente)

        texto_pt = ''
        if 'texto_pt' in col_idx and len(row) > col_idx['texto_pt'] and row[col_idx['texto_pt']]:
            texto_pt = str(row[col_idx['texto_pt']]).strip()

        idioma_linha = None
        texto_alvo = ''

        if col_idioma_explicito is not None and len(row) > col_idioma_explicito:
            codigo = str(row[col_idioma_explicito]).strip().lower()
            if codigo in sigla_para_nome:
                idioma_linha = sigla_para_nome[codigo]
                for idioma_norm, col_idx_idioma in colunas_texto.items():
                    if idioma_norm == idioma_linha:
                        if len(row) > col_idx_idioma and row[col_idx_idioma]:
                            texto_alvo = str(row[col_idx_idioma]).strip()
                        break

        if not idioma_linha or not texto_alvo:
            for idioma_norm, col_idx_idioma in colunas_texto.items():
                if len(row) > col_idx_idioma and row[col_idx_idioma] and str(row[col_idx_idioma]).strip():
                    idioma_linha = idioma_norm
                    texto_alvo = str(row[col_idx_idioma]).strip()
                    break

        if idioma_linha and not aulas_dict[aula_id]['idioma_meta']:
            aulas_dict[aula_id]['idioma_meta'] = idioma_linha

        pergunta = ''
        resposta = ''
        alternativas = []
        if 'pergunta' in col_idx and len(row) > col_idx['pergunta'] and row[col_idx['pergunta']]:
            pergunta = str(row[col_idx['pergunta']]).strip()
        if 'resposta' in col_idx and len(row) > col_idx['resposta'] and row[col_idx['resposta']]:
            resposta = str(row[col_idx['resposta']]).strip()
        if 'alternativas' in col_idx and len(row) > col_idx['alternativas'] and row[col_idx['alternativas']]:
            alternativas = [a.strip() for a in str(row[col_idx['alternativas']]).split(',') if a.strip()]
        if not alternativas and resposta:
            alternativas = [resposta]

        audio = False
        if 'audio' in col_idx and len(row) > col_idx['audio'] and row[col_idx['audio']]:
            audio = str(row[col_idx['audio']]).strip().upper() == 'SIM'

        duracao = 2
        if 'duracao' in col_idx and len(row) > col_idx['duracao'] and row[col_idx['duracao']]:
            try:
                duracao = int(float(row[col_idx['duracao']]))
            except Exception:
                pass

        if tipo_secao == 'vocabulario' and texto_pt and texto_alvo:
            secao_existente['itens'].append({'pt': texto_pt, 'alvo': texto_alvo})
        elif tipo_secao in ['apresentacao', 'gramatica', 'dialogo']:
            if texto_pt:
                secao_existente['texto_pt'] += texto_pt + '\n\n'
            if texto_alvo:
                secao_existente['texto_alvo'] += texto_alvo + '\n\n'
        elif tipo_secao == 'quiz' and pergunta:
            secao_existente['itens'].append({
                'pergunta': pergunta, 'resposta': resposta, 'alternativas': alternativas
            })

        if audio:
            secao_existente['audio'] = True
        secao_existente['duracao'] = duracao

    aulas_lista = []
    for aula_id, aula_data in aulas_dict.items():
        if not aula_data['idioma_meta']:
            continue

        secoes_finais = []
        for sec in aula_data['secoes_ordenadas']:
            tipo = sec['tipo']
            if tipo in ['apresentacao', 'gramatica', 'dialogo']:
                if sec.get('texto_pt') or sec.get('texto_alvo'):
                    secoes_finais.append({
                        'tipo': tipo, 'texto_pt': sec.get('texto_pt', '').strip(),
                        'texto_alvo': sec.get('texto_alvo', '').strip(),
                        'audio': sec.get('audio', False), 'duracao': sec.get('duracao', 2)
                    })
            elif tipo == 'vocabulario' and sec.get('itens'):
                secoes_finais.append({
                    'tipo': 'vocabulario', 'palavras': sec['itens'],
                    'audio': sec.get('audio', False), 'duracao': sec.get('duracao', 2)
                })
            elif tipo == 'quiz':
                for item in sec.get('itens', []):
                    if 'pergunta' not in item:
                        continue
                    secoes_finais.append({
                        'tipo': 'quiz', 'pergunta': item['pergunta'],
                        'resposta': item.get('resposta', ''),
                        'alternativas': item.get('alternativas', []),
                        'audio': sec.get('audio', False), 'duracao': sec.get('duracao', 2)
                    })

        if not secoes_finais:
            continue

        aulas_lista.append({
            'id': aula_data['id'], 'nivel': aula_data['nivel'],
            'idioma_meta': aula_data['idioma_meta'], 'familia': aula_data['familia'],
            'titulo': aula_data['titulo'], 'secoes': secoes_finais
        })

    logger.info(f"Total de aulas processadas: {len(aulas_lista)}")
    return aulas_lista


# ==================== TRADUÇÃO ====================
def traduzir_texto(texto, idioma_destino, idioma_origem='pt'):
    if not texto or not texto.strip():
        return texto
    dest_code = LANG_MAP.get(idioma_destino.lower(), idioma_destino.lower())
    if dest_code == 'pt':
        return texto
    if not hasattr(traduzir_texto, '_cache'):
        traduzir_texto._cache = {}
    cache_key = f"{texto}_{dest_code}"
    if cache_key in traduzir_texto._cache:
        return traduzir_texto._cache[cache_key]
    try:
        from deep_translator import GoogleTranslator
        tradutor = GoogleTranslator(source=idioma_origem, target=dest_code)
        resultado = tradutor.translate(texto)
        traduzir_texto._cache[cache_key] = resultado
        time.sleep(0.5)
        return resultado
    except Exception:
        try:
            from googletrans import Translator
            tradutor = Translator()
            resultado = tradutor.translate(texto, src=idioma_origem, dest=dest_code)
            traduzir_texto._cache[cache_key] = resultado.text
            time.sleep(0.5)
            return resultado.text
        except Exception:
            return texto


# ==================== RANKING / PROGRESSO / DOMÍNIO ====================
def registrar_pontuacao(dados_jogador):
    try:
        service = get_sheets_service()
        if not service:
            return False
        now = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        perfeicao = "Sim" if dados_jogador.get('erros', 0) == 0 and dados_jogador.get('modo') in ['desafio', 'poliglota', 'treino'] else "Não"
        row = [
            now, dados_jogador.get('nome', 'Anônimo'), dados_jogador.get('modo', ''),
            ', '.join(dados_jogador.get('tipos', [])),
            ', '.join(dados_jogador.get('idiomas', [])),
            ', '.join(dados_jogador.get('topicos', [])),
            dados_jogador.get('sentido', ''),
            dados_jogador.get('total_perguntas', 0),
            dados_jogador.get('acertos', 0), dados_jogador.get('erros', 0),
            dados_jogador.get('rodadas', 1), dados_jogador.get('pontos', 0),
            dados_jogador.get('max_consecutivo', 0), perfeicao
        ]
        service.spreadsheets().values().append(
            spreadsheetId=PLANILHA_ID, range=f"{RANKING_SHEET_NAME}!A:N",
            valueInputOption="RAW", body={'values': [row]}
        ).execute()
        return True
    except Exception as e:
        logger.error(f"Erro ao registrar pontuação: {e}")
        return False


def obter_distratores(idioma, qtd=8):
    conjuntos = {
        "russo": "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
        "árabe": "ابتثجحخدذرزسشصضطظعغفقكلمنهوي",
        "hindi": "अआइईउऊऋएऐओऔकखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह",
        "chinês": "的一是不了人我在有他这中大来上国个到说们为子和你地也道下时得对生过年出自",
        "japonês": "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをん",
        "coreano": "가나다라마바사아자차카타파하",
        "grego": "αβγδεζηθικλμνξοπρστυφχψω",
        "bengalês": "অআইঈউঊঋএঐওঔকখগঘঙচছজঝঞটঠডঢণতথদধনপফবভমযরলশষসহ",
        "iraniano": "ابتثجحخدذرزسشصضطظعغفقكلمنهوي",
        "urdu": "ابتثجحخدذرزسشصضطظعغفقكلمنهوي",
    }
    conjunto = conjuntos.get(idioma.lower(), "abcdefghijklmnopqrstuvwxyz")
    caracteres = list(set(conjunto))
    random.shuffle(caracteres)
    return caracteres[:qtd]


def gerar_partes_teclado(resposta: str, idioma: str, nivel: str = "facil", alternativas: list = None) -> list:
    ocidentais = [
        "português", "portugues", "inglês", "ingles", "espanhol", "español",
        "francês", "frances", "alemão", "alemao", "italiano", "holandês", "holandes",
        "turco", "guarani", "indonésio", "indonesio", "vietnamita", "swahili",
        "hauçá", "hausa", "iorubá", "ioruba"
    ]
    if idioma.lower() in ocidentais:
        if idioma.lower() in ['alemão', 'alemao'] and 'ß' in resposta:
            return ['ß']
        return []
    texto_original = resposta
    if alternativas:
        for alt in alternativas:
            if any(ord(c) > 127 for c in alt):
                texto_original = alt
                break
    limpa = texto_original.strip()
    partes_corretas = list(limpa)
    partes_unicas = []
    for p in partes_corretas:
        if p not in partes_unicas and p.strip():
            partes_unicas.append(p)
    if nivel == "facil":
        random.shuffle(partes_unicas)
        return partes_unicas
    else:
        distratores = obter_distratores(idioma, qtd=10)
        todos = list(set(partes_unicas + distratores))
        random.shuffle(todos)
        return todos


def calcular_score_dominio(acertos, erros, total_encontros=0, historico_recente=None):
    if historico_recente:
        pesos = [5, 4, 3, 2, 1]
        score_total = 0
        peso_total = 0
        for i, resultado in enumerate(historico_recente[:5]):
            peso = pesos[i] if i < len(pesos) else 1
            score_total += (1 if resultado == 'acerto' else 0) * peso
            peso_total += peso
        return round((score_total / peso_total) * 100) if peso_total else 0
    if total_encontros < 2:
        return 0
    total = acertos + erros
    if total == 0:
        return 0
    return round((acertos / total) * 100)


def classificar_dominio(score, total_encontros=0):
    if total_encontros < 3:
        return "novo"
    if score <= 30:
        return "novo"
    elif score <= 50:
        return "iniciante"
    elif score <= 75:
        return "aprendendo"
    elif score <= 90:
        return "consolidando"
    else:
        return "dominado"


def get_emoji_dominio(status):
    return {"novo":"🔴","iniciante":"🟠","aprendendo":"🟡","consolidando":"🟢","dominado":"⭐"}.get(status, "⚪")


def get_cor_dominio(status):
    return {"novo":"#ff4444","iniciante":"#ff8844","aprendendo":"#ffaa33","consolidando":"#88cc44","dominado":"#44aa44"}.get(status, "#cccccc")


def obter_progresso_jogador(nome):
    try:
        service = get_sheets_service()
        if not service:
            return {}
        result = service.spreadsheets().values().get(
            spreadsheetId=PLANILHA_ID, range=f"{PROGRESSO_SHEET_NAME}!A:J"
        ).execute()
        valores = result.get('values', [])
        progresso = {}
        for row in valores[1:]:
            if len(row) < 9:
                continue
            if row[0].strip().lower() != nome.lower():
                continue
            idioma = row[1].strip() if len(row) > 1 else ""
            palavra = row[2].strip() if len(row) > 2 else ""
            topico = row[3].strip() if len(row) > 3 else ""
            tipo = row[4].strip() if len(row) > 4 else "palavra"
            acertos = int(row[5]) if len(row) > 5 and row[5].isdigit() else 0
            erros = int(row[6]) if len(row) > 6 and row[6].isdigit() else 0
            ultima_vez = row[7].strip() if len(row) > 7 else ""
            status = row[8].strip() if len(row) > 8 else "novo"
            total_encontros = acertos + erros
            score = int(row[9]) if len(row) > 9 and row[9].isdigit() else calcular_score_dominio(acertos, erros, total_encontros)
            chave = f"{palavra}|{idioma}|{tipo}"
            progresso[chave] = {
                "palavra": palavra, "idioma": idioma, "topico": topico, "tipo": tipo,
                "acertos": acertos, "erros": erros, "total_encontros": total_encontros,
                "ultima_vez": ultima_vez, "status": status, "score": score
            }
        return progresso
    except Exception as e:
        logger.error(f"Erro ao obter progresso: {e}")
        return {}


def obter_resumo_dominio(nome):
    progresso = obter_progresso_jogador(nome)
    if not progresso:
        return None
    contagem = {"novo":0,"iniciante":0,"aprendendo":0,"consolidando":0,"dominado":0}
    topicos = defaultdict(lambda: {"total":0,"dominados":0,"score_medio":0,"palavras":{"total":0,"dominados":0},"frases":{"total":0,"dominados":0}})
    idiomas = defaultdict(lambda: {"total":0,"dominados":0,"score_medio":0})
    scores = []
    for chave, prog in progresso.items():
        status = classificar_dominio(prog["score"], prog["total_encontros"])
        contagem[status] += 1
        scores.append(prog["score"])
        topico = prog.get("topico", "Sem tópico")
        idioma = prog.get("idioma", "")
        tipo = prog.get("tipo", "palavra")
        topicos[topico]["total"] += 1
        topicos[topico]["score_medio"] += prog["score"]
        if status == "dominado":
            topicos[topico]["dominados"] += 1
        if tipo == "palavra":
            topicos[topico]["palavras"]["total"] += 1
            if status == "dominado":
                topicos[topico]["palavras"]["dominados"] += 1
        elif tipo == "frase":
            topicos[topico]["frases"]["total"] += 1
            if status == "dominado":
                topicos[topico]["frases"]["dominados"] += 1
        if idioma:
            idiomas[idioma]["total"] += 1
            idiomas[idioma]["score_medio"] += prog["score"]
            if status == "dominado":
                idiomas[idioma]["dominados"] += 1
    for topico in topicos:
        if topicos[topico]["total"] > 0:
            topicos[topico]["score_medio"] = round(topicos[topico]["score_medio"] / topicos[topico]["total"])
            topicos[topico]["pct_dominado"] = round((topicos[topico]["dominados"] / topicos[topico]["total"]) * 100)
    for idioma in idiomas:
        if idiomas[idioma]["total"] > 0:
            idiomas[idioma]["score_medio"] = round(idiomas[idioma]["score_medio"] / idiomas[idioma]["total"])
            idiomas[idioma]["pct_dominado"] = round((idiomas[idioma]["dominados"] / idiomas[idioma]["total"]) * 100)
    score_geral = round(sum(scores) / len(scores)) if scores else 0
    total_itens = len(progresso)
    total_dominados = contagem["dominado"]
    pct_geral = round((total_dominados / total_itens) * 100) if total_itens > 0 else 0
    sugestao = None
    topicos_ordenados = sorted(topicos.items(), key=lambda x: x[1].get("pct_dominado", 0))
    if topicos_ordenados:
        topico_sugerido = topicos_ordenados[0]
        if topico_sugerido[1].get("pct_dominado", 0) < 100:
            sugestao = {
                "topico": topico_sugerido[0], "pct": topico_sugerido[1]["pct_dominado"],
                "faltam": topico_sugerido[1]["total"] - topico_sugerido[1]["dominados"]
            }
    return {
        "score_geral": score_geral, "pct_geral": pct_geral,
        "total_itens": total_itens, "total_dominados": total_dominados,
        "contagem_status": contagem,
        "por_topico": {k: dict(v) for k, v in topicos.items()},
        "por_idioma": {k: dict(v) for k, v in idiomas.items()},
        "sugestao": sugestao
    }


def filtrar_por_srs(itens, progresso):
    hoje = datetime.now().date()
    itens_novos, itens_revisao, itens_dominados = [], [], []
    for item in itens:
        chave = f"{item['pt']}|{item['idioma']}|{item['tipo']}"
        prog = progresso.get(chave)
        if not prog:
            itens_novos.append(item)
        else:
            score = prog["score"]
            dominio = classificar_dominio(score, prog["total_encontros"])
            if dominio == "dominado":
                itens_dominados.append(item)
            elif dominio in ["aprendendo", "consolidando"]:
                if prog.get("ultima_vez"):
                    try:
                        ultima = datetime.strptime(prog["ultima_vez"], "%d/%m/%Y").date()
                        dias_passados = (hoje - ultima).days
                        intervalo = min(30, 2 ** (prog["total_encontros"] - 1))
                        if dias_passados >= intervalo:
                            itens_revisao.append(item)
                        else:
                            itens_dominados.append(item)
                    except Exception:
                        itens_revisao.append(item)
                else:
                    itens_revisao.append(item)
            else:
                itens_novos.append(item)
    return itens_novos, itens_revisao, itens_dominados


def obter_analise_coletiva():
    agora = datetime.now()
    if cache_analise_coletiva["dados"] is not None and cache_analise_coletiva["timestamp"] is not None:
        if (agora - cache_analise_coletiva["timestamp"]).seconds < 1800:
            return cache_analise_coletiva["dados"]
    try:
        service = get_sheets_service()
        if not service:
            return {"dificuldade_itens": {}, "sugestoes_topicos": []}
        result = service.spreadsheets().values().get(
            spreadsheetId=PLANILHA_ID, range=f"{PROGRESSO_SHEET_NAME}!A:J"
        ).execute()
        valores = result.get('values', [])
    except Exception as e:
        logger.error(f"Erro ao ler Progresso para análise coletiva: {e}")
        return {"dificuldade_itens": {}, "sugestoes_topicos": []}
    item_stats = defaultdict(lambda: {"acertos": 0, "erros": 0, "topico": ""})
    for row in valores[1:]:
        if len(row) < 9:
            continue
        palavra = row[2].strip() if len(row) > 2 else ""
        idioma = row[1].strip() if len(row) > 1 else ""
        tipo = row[4].strip() if len(row) > 4 else "palavra"
        topico = row[3].strip() if len(row) > 3 else ""
        acertos = int(row[5]) if len(row) > 5 and row[5].isdigit() else 0
        erros = int(row[6]) if len(row) > 6 and row[6].isdigit() else 0
        if not palavra or not idioma:
            continue
        chave = f"{palavra}|{idioma}|{tipo}"
        item_stats[chave]["acertos"] += acertos
        item_stats[chave]["erros"] += erros
        if topico:
            item_stats[chave]["topico"] = topico
    dificuldade_itens = {}
    topicos_itens = defaultdict(list)
    for chave, stats in item_stats.items():
        total = stats["acertos"] + stats["erros"]
        if total == 0:
            continue
        taxa_erro = stats["erros"] / total
        if taxa_erro < 0.2:
            classificacao = "fácil"
        elif taxa_erro <= 0.5:
            classificacao = "médio"
        else:
            classificacao = "difícil"
        dificuldade_itens[chave] = {
            "taxa_erro": round(taxa_erro, 2), "classificacao": classificacao,
            "total_respostas": total
        }
        topico = stats["topico"]
        if topico:
            topicos_itens[topico].append(taxa_erro)
    sugestoes_topicos = []
    for topico, taxas in topicos_itens.items():
        if len(taxas) >= 3:
            try:
                var = variance(taxas)
            except Exception:
                var = 0
            if var > 0.08:
                mediana = sorted(taxas)[len(taxas)//2]
                faceis = [t for t in taxas if t <= mediana]
                dificeis = [t for t in taxas if t > mediana]
                sugestoes_topicos.append({
                    "topico": topico, "variância": round(var, 4),
                    "sugestao": f"Dividir em '{topico} - Fácil' e '{topico} - Difícil'",
                    "itens_fáceis": len(faceis), "itens_difíceis": len(dificeis)
                })
    dados = {"dificuldade_itens": dificuldade_itens, "sugestoes_topicos": sugestoes_topicos}
    cache_analise_coletiva["dados"] = dados
    cache_analise_coletiva["timestamp"] = agora
    return dados


def verificar_jogador_iniciante(nome):
    try:
        service = get_sheets_service()
        if not service:
            return True
        result = service.spreadsheets().values().get(
            spreadsheetId=PLANILHA_ID, range=f"{JOGADORES_SHEET_NAME}!A:F"
        ).execute()
        values = result.get('values', [])
        for row in values[1:]:
            if len(row) > 0 and row[0].strip().lower() == nome.lower():
                partidas = int(row[4]) if len(row) > 4 and row[4].isdigit() else 0
                return partidas < 5
        return True
    except Exception:
        return True


def obter_metricas_jogador(nome):
    try:
        service = get_sheets_service()
        if not service:
            return None
        try:
            result_prog = service.spreadsheets().values().get(
                spreadsheetId=PLANILHA_ID, range=f"{PROGRESSO_SHEET_NAME}!A:J"
            ).execute()
            progresso = result_prog.get('values', [])
        except Exception:
            progresso = []
        result_rank = service.spreadsheets().values().get(
            spreadsheetId=PLANILHA_ID, range=f"{RANKING_SHEET_NAME}!A:N"
        ).execute()
        ranking = result_rank.get('values', [])
        partidas = [row for row in ranking[1:] if len(row) > 1 and row[1].strip().lower() == nome.lower()]
        topicos_stats = defaultdict(lambda: {
            "palavras": {"acertos": 0, "erros": 0, "total": 0},
            "frases": {"acertos": 0, "erros": 0, "total": 0},
            "geral": {"acertos": 0, "erros": 0, "total": 0}
        })
        idiomas_stats = defaultdict(lambda: {
            "palavras": {"acertos": 0, "erros": 0, "total": 0},
            "frases": {"acertos": 0, "erros": 0, "total": 0},
            "geral": {"acertos": 0, "erros": 0, "total": 0}
        })
        idioma_topicos_stats = defaultdict(lambda: defaultdict(lambda: {
            "palavras": {"acertos": 0, "erros": 0, "total": 0},
            "frases": {"acertos": 0, "erros": 0, "total": 0},
            "geral": {"acertos": 0, "erros": 0, "total": 0}
        }))
        if len(progresso) > 1:
            for row in progresso[1:]:
                if len(row) < 9:
                    continue
                if (row[0] or "").strip().lower() != nome.lower():
                    continue
                idioma = row[1].strip() if len(row) > 1 else ""
                topico = row[3].strip() if len(row) > 3 else ""
                tipo = row[4].strip() if len(row) > 4 else "palavra"
                acertos = int(row[5]) if len(row) > 5 and row[5].isdigit() else 0
                erros = int(row[6]) if len(row) > 6 and row[6].isdigit() else 0
                if not topico:
                    continue
                grupo = "frases" if tipo == "frase" else "palavras"
                topicos_stats[topico][grupo]["acertos"] += acertos
                topicos_stats[topico][grupo]["erros"] += erros
                topicos_stats[topico][grupo]["total"] += 1
                if idioma:
                    idiomas_stats[idioma][grupo]["acertos"] += acertos
                    idiomas_stats[idioma][grupo]["erros"] += erros
                    idiomas_stats[idioma][grupo]["total"] += 1
                topicos_stats[topico]["geral"]["acertos"] += acertos
                topicos_stats[topico]["geral"]["erros"] += erros
                topicos_stats[topico]["geral"]["total"] += 1
                if idioma:
                    idiomas_stats[idioma]["geral"]["acertos"] += acertos
                    idiomas_stats[idioma]["geral"]["erros"] += erros
                    idiomas_stats[idioma]["geral"]["total"] += 1
                    idioma_topicos_stats[idioma][topico][grupo]["acertos"] += acertos
                    idioma_topicos_stats[idioma][topico][grupo]["erros"] += erros
                    idioma_topicos_stats[idioma][topico][grupo]["total"] += 1
                    idioma_topicos_stats[idioma][topico]["geral"]["acertos"] += acertos
                    idioma_topicos_stats[idioma][topico]["geral"]["erros"] += erros
                    idioma_topicos_stats[idioma][topico]["geral"]["total"] += 1
        total_partidas = len(partidas)
        total_pontos = sum(int(row[11]) for row in partidas if len(row) > 11 and row[11].isdigit())
        perfil = "casual"
        if total_partidas >= 10:
            perfil = "regular"
        if total_partidas >= 20:
            perfil = "intensivo"

        def calcular_taxa(acertos, erros):
            total = acertos + erros
            return round((acertos / total * 100)) if total > 0 else 0

        topicos_formatados = []
        for topico, stats in sorted(topicos_stats.items()):
            topicos_formatados.append({
                "nome": topico,
                "palavras": {"taxa": calcular_taxa(stats["palavras"]["acertos"], stats["palavras"]["erros"]), "total": stats["palavras"]["total"]},
                "frases": {"taxa": calcular_taxa(stats["frases"]["acertos"], stats["frases"]["erros"]), "total": stats["frases"]["total"]},
                "geral": {"taxa": calcular_taxa(stats["geral"]["acertos"], stats["geral"]["erros"]), "total": stats["geral"]["total"]}
            })
        idiomas_formatados = []
        for idioma, stats in sorted(idiomas_stats.items()):
            idiomas_formatados.append({
                "idioma": idioma,
                "palavras": {"taxa": calcular_taxa(stats["palavras"]["acertos"], stats["palavras"]["erros"]), "total": stats["palavras"]["total"]},
                "frases": {"taxa": calcular_taxa(stats["frases"]["acertos"], stats["frases"]["erros"]), "total": stats["frases"]["total"]},
                "geral": {"taxa": calcular_taxa(stats["geral"]["acertos"], stats["geral"]["erros"]), "total": stats["geral"]["total"]}
            })
        por_idioma_topico = {}
        for idioma, topicos_dict in idioma_topicos_stats.items():
            topicos_list = []
            for topico, stats in sorted(topicos_dict.items()):
                topicos_list.append({
                    "nome": topico,
                    "palavras": {"taxa": calcular_taxa(stats["palavras"]["acertos"], stats["palavras"]["erros"]), "total": stats["palavras"]["total"]},
                    "frases": {"taxa": calcular_taxa(stats["frases"]["acertos"], stats["frases"]["erros"]), "total": stats["frases"]["total"]},
                    "geral": {"taxa": calcular_taxa(stats["geral"]["acertos"], stats["geral"]["erros"]), "total": stats["geral"]["total"]}
                })
            por_idioma_topico[idioma] = topicos_list
        total_acertos_geral = sum(s["geral"]["acertos"] for s in topicos_stats.values())
        total_erros_geral = sum(s["geral"]["erros"] for s in topicos_stats.values())
        return {
            "total_partidas": total_partidas, "total_pontos": total_pontos,
            "total_acertos": total_acertos_geral, "total_erros": total_erros_geral,
            "taxa_acerto_geral": calcular_taxa(total_acertos_geral, total_erros_geral),
            "perfil": perfil, "por_idioma": idiomas_formatados,
            "por_topico": topicos_formatados, "por_idioma_topico": por_idioma_topico
        }
    except Exception as e:
        logger.error(f"Erro ao obter métricas: {e}")
        return None


# ==================== MONTAGEM DE PERGUNTAS (compartilhada) ====================
def montar_pergunta(item, sentido, lingua_base, nivel_teclado):
    """
    Monta o dicionário de pergunta no formato consumido pelo front.
    IMPORTANTE: aqui garantimos que audio_text e audio_answer_text SEMPRE existam,
    com os idiomas corretos, para que os botões de áudio funcionem nos dois sentidos.
    """
    texto_pt = item['pt']
    texto_estrangeiro = item['estrangeiro']

    if lingua_base != 'português':
        pergunta_traduzida = traduzir_texto(texto_pt, lingua_base)
    else:
        pergunta_traduzida = texto_pt

    if sentido == 'pt_to_idioma':
        pergunta_texto = pergunta_traduzida
        resposta_correta = texto_estrangeiro
        audio_lang = lingua_base
        answer_lang_name = item['idioma']
    elif sentido == 'idioma_to_pt':
        pergunta_texto = texto_estrangeiro
        resposta_correta = texto_pt
        audio_lang = item['idioma']
        answer_lang_name = 'português'
    else:
        if random.choice([True, False]):
            pergunta_texto = pergunta_traduzida
            resposta_correta = texto_estrangeiro
            audio_lang = lingua_base
            answer_lang_name = item['idioma']
        else:
            pergunta_texto = texto_estrangeiro
            resposta_correta = texto_pt
            audio_lang = item['idioma']
            answer_lang_name = 'português'

    idioma_code = LANG_MAP.get(item['idioma'].lower(), 'pt') if item['idioma'] else 'pt'
    audio_answer_lang_code = LANG_MAP.get(answer_lang_name.lower(), 'pt')

    # Sempre preenche áudio da pergunta e da resposta
    audio_text = pergunta_texto
    audio_text_lang_name = audio_lang
    audio_answer_text = resposta_correta
    audio_answer_lang_name = answer_lang_name

    if audio_lang == 'pt' or audio_lang == 'português':
        resposta_correta_lista = item.get('alternativas', [resposta_correta])
        if resposta_correta not in resposta_correta_lista:
            resposta_correta_lista.insert(0, resposta_correta)
    else:
        resposta_correta_lista = [resposta_correta]

    return {
        "tipo": item['tipo'],
        "idioma": item['idioma'],
        "idioma_code": idioma_code,
        "pt": texto_pt,
        "estrangeiro": texto_estrangeiro,
        "pergunta_texto": pergunta_texto,
        "resposta_correta": resposta_correta,
        "resposta_correta_lista": resposta_correta_lista,
        "audio_lang": audio_text_lang_name,
        "audio_text": audio_text,
        "audio_answer_text": audio_answer_text,
        "audio_answer_lang": audio_answer_lang_name,
        "alternativas": item.get('alternativas', []),
        "conceito": item['pt'],
        "topico": item.get('topico', ''),
        "dificuldade": item.get('dificuldade', 'dificil'),
        "teclado_partes": gerar_partes_teclado(resposta_correta, item['idioma'], nivel_teclado, resposta_correta_lista),
        "lingua_base": lingua_base
    }


# ==================== ROTAS PRINCIPAIS ====================
@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/config-padrao', methods=['GET'])
def api_config_padrao():
    """
    Configuração usada pela aba 'Jogo' (rápida, sem configuração).
    Retorna o idioma padrão e parâmetros fixos.
    """
    idiomas = cache.get("idiomas", [])
    idioma_padrao = 'inglês' if 'inglês' in idiomas else (idiomas[0] if idiomas else 'inglês')
    return jsonify({
        "idioma_padrao": idioma_padrao,
        "idiomas_disponiveis": idiomas,
        "sentido": "aleatorio",
        "numero_perguntas": 10,
        "nivel_teclado": "auto",
        "dificuldade": "facil"
    })


@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.json
    nome = data.get('nome', '').strip()
    if not nome:
        return jsonify({"erro": "Nome é obrigatório"}), 400
    try:
        service = get_sheets_service()
        if not service:
            return jsonify({"erro": "Erro de autenticação"}), 500
        result = service.spreadsheets().values().get(
            spreadsheetId=PLANILHA_ID, range=f"{JOGADORES_SHEET_NAME}!A:F"
        ).execute()
        values = result.get('values', [])
        jogador = None
        for row in values[1:]:
            if len(row) > 0 and row[0].strip().lower() == nome.lower():
                jogador = {
                    "nome": row[0],
                    "criado_em": row[2] if len(row) > 2 else "",
                    "ultimo_login": row[3] if len(row) > 3 else "",
                    "total_partidas": int(row[4]) if len(row) > 4 and row[4].isdigit() else 0,
                    "total_pontos": int(row[5]) if len(row) > 5 and row[5].isdigit() else 0,
                }
                break
        if jogador:
            now = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            for i, row in enumerate(values):
                if len(row) > 0 and row[0].strip().lower() == nome.lower():
                    service.spreadsheets().values().update(
                        spreadsheetId=PLANILHA_ID, range=f"{JOGADORES_SHEET_NAME}!D{i+1}",
                        valueInputOption="RAW", body={'values': [[now]]}
                    ).execute()
                    break
            metricas = obter_metricas_jogador(nome)
            dominio = obter_resumo_dominio(nome)
            return jsonify({"existe": True, "jogador": jogador, "metricas": metricas, "dominio": dominio})
        else:
            now = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            new_row = [nome, "", now, now, "0", "0"]
            service.spreadsheets().values().append(
                spreadsheetId=PLANILHA_ID, range=f"{JOGADORES_SHEET_NAME}!A:F",
                valueInputOption="RAW", body={'values': [new_row]}
            ).execute()
            return jsonify({
                "existe": False,
                "jogador": {"nome": nome, "criado_em": now, "total_partidas": 0, "total_pontos": 0},
                "metricas": None, "dominio": None
            })
    except Exception as e:
        logger.error(f"Erro no login: {e}")
        return jsonify({"erro": "Falha ao processar login"}), 500


@app.route('/api/dominio', methods=['GET'])
def api_dominio():
    nome = request.args.get('nome', '').strip()
    if not nome:
        return jsonify({"erro": "Nome é obrigatório"}), 400
    resumo = obter_resumo_dominio(nome)
    if resumo:
        return jsonify(resumo)
    return jsonify({"erro": "Jogador não encontrado ou sem dados"}), 404


@app.route('/api/salvar-progresso', methods=['POST'])
def api_salvar_progresso():
    data = request.json
    nome = data.get('nome', '').strip()
    if not nome or nome == 'Anônimo':
        return jsonify({"sucesso": False, "erro": "Nome inválido"}), 400
    try:
        service = get_sheets_service()
        if not service:
            return jsonify({"sucesso": False, "erro": "Erro de autenticação"}), 500
        result = service.spreadsheets().values().get(
            spreadsheetId=PLANILHA_ID, range=f"{JOGADORES_SHEET_NAME}!A:F"
        ).execute()
        values = result.get('values', [])
        for i, row in enumerate(values):
            if len(row) > 0 and row[0].strip().lower() == nome.lower():
                partidas_atual = int(row[4]) if len(row) > 4 and row[4].isdigit() else 0
                pontos_atual = int(row[5]) if len(row) > 5 and row[5].isdigit() else 0
                novos_dados = [str(partidas_atual + 1), str(pontos_atual + data.get('pontos', 0))]
                service.spreadsheets().values().update(
                    spreadsheetId=PLANILHA_ID, range=f"{JOGADORES_SHEET_NAME}!E{i+1}:F{i+1}",
                    valueInputOption="RAW", body={'values': [novos_dados]}
                ).execute()
                break
        if data.get('sessao'):
            sessao = data['sessao']
            row_sessao = [
                nome, sessao.get('data', datetime.now().strftime("%d/%m/%Y %H:%M:%S")),
                str(sessao.get('duracao_min', 0)), str(sessao.get('itens_respondidos', 0)),
                sessao.get('perfil', 'regular')
            ]
            service.spreadsheets().values().append(
                spreadsheetId=PLANILHA_ID, range=f"{SESSOES_SHEET_NAME}!A:E",
                valueInputOption="RAW", body={'values': [row_sessao]}
            ).execute()
        if data.get('progresso'):
            for prog in data['progresso']:
                total = prog.get('acertos', 0) + prog.get('erros', 0)
                score = calcular_score_dominio(prog.get('acertos', 0), prog.get('erros', 0), total)
                status = classificar_dominio(score, total)
                row_prog = [
                    nome, prog.get('idioma', ''), prog.get('palavra', ''),
                    prog.get('topico', ''), prog.get('tipo', 'palavra'),
                    str(prog.get('acertos', 0)), str(prog.get('erros', 0)),
                    prog.get('ultima_vez', datetime.now().strftime("%d/%m/%Y")),
                    status, str(score)
                ]
                service.spreadsheets().values().append(
                    spreadsheetId=PLANILHA_ID, range=f"{PROGRESSO_SHEET_NAME}!A:J",
                    valueInputOption="RAW", body={'values': [row_prog]}
                ).execute()
        return jsonify({"sucesso": True})
    except Exception as e:
        logger.error(f"Erro ao salvar progresso: {e}")
        return jsonify({"sucesso": False, "erro": str(e)}), 500


@app.route('/api/metricas', methods=['GET'])
def api_metricas():
    nome = request.args.get('nome', '').strip()
    if not nome:
        return jsonify({"erro": "Nome é obrigatório"}), 400
    metricas = obter_metricas_jogador(nome)
    if metricas:
        return jsonify(metricas)
    return jsonify({"erro": "Jogador não encontrado ou sem dados"}), 404


@app.route('/api/analise-coletiva', methods=['GET'])
def api_analise_coletiva():
    return jsonify(obter_analise_coletiva())


@app.route('/api/atualizar', methods=['POST'])
def api_atualizar():
    data = request.json or {}
    planilha_id = data.get('planilha_id', PLANILHA_ID).strip()
    try:
        dados_brutos = carregar_planilha(planilha_id, f"{ORIGINAL_SHEET}!A:Z")
        if not dados_brutos:
            return jsonify({"erro": "Falha ao ler aba Limpa"}), 500
        itens, topicos, idiomas = processar_dados(dados_brutos)
        service = get_sheets_service()
        dados_aulas = []
        if service:
            result = service.spreadsheets().values().get(
                spreadsheetId=planilha_id, range=f"{SHEET_NAME}!A:ZZ"
            ).execute()
            dados_aulas = result.get('values', [])
        aulas = processar_aulas_teste(dados_aulas) if dados_aulas else []
        cache["itens"] = itens
        cache["topicos"] = topicos
        cache["idiomas"] = idiomas
        cache["aulas"] = aulas
        cache["ultima_atualizacao"] = datetime.now().isoformat()
        logger.info(f"Cache atualizado: {len(itens)} itens, {len(aulas)} aulas")
        # contagem de dificuldade por idioma (para debug/UX)
        contagem = defaultdict(lambda: {"facil": 0, "dificil": 0})
        for it in itens:
            contagem[it["idioma"]][it.get("dificuldade", "dificil")] += 1
        return jsonify({
            "total_itens": len(itens),
            "topicos": topicos,
            "idiomas": idiomas,
            "total_aulas": len(aulas),
            "dificuldade_por_idioma": {k: dict(v) for k, v in contagem.items()},
            "ultima_atualizacao": cache["ultima_atualizacao"]
        })
    except Exception as e:
        logger.error(f"Erro ao atualizar dados: {e}")
        traceback.print_exc()
        return jsonify({"erro": str(e)}), 500

@app.route('/favicon.ico')
def favicon():
    return '', 204

@app.route('/api/linguas-disponiveis', methods=['GET'])
def api_linguas_disponiveis():
    linguas = sorted([k for k in LANG_MAP.keys() if k != 'português'])
    linguas.insert(0, 'português')
    return jsonify({"linguas": linguas})


@app.route('/api/salvar-lingua-base', methods=['POST'])
def api_salvar_lingua_base():
    data = request.json
    usuario_id = data.get('usuario_id')
    lingua_base = data.get('lingua_base')
    if not usuario_id or not lingua_base:
        return jsonify({"erro": "Dados incompletos"}), 400
    if not hasattr(app, 'linguas_base_cache'):
        app.linguas_base_cache = {}
    app.linguas_base_cache[usuario_id] = {
        "lingua_base": lingua_base, "updated_at": datetime.now().isoformat()
    }
    return jsonify({"sucesso": True, "mensagem": f"Língua base alterada para {lingua_base}"})


@app.route('/api/lingua-base-usuario', methods=['GET'])
def api_lingua_base_usuario():
    usuario_id = request.args.get('usuario_id', '')
    if not usuario_id or not hasattr(app, 'linguas_base_cache'):
        return jsonify({"lingua_base": "português"})
    pref = app.linguas_base_cache.get(usuario_id, {})
    return jsonify({"lingua_base": pref.get("lingua_base", "português")})


# ==================== ROTAS DO MODO AULAS ====================
ORDEM_SECOES = ['apresentacao', 'vocabulario', 'gramatica', 'dialogo', 'quiz']


@app.route('/api/aulas', methods=['GET'])
def api_aulas():
    idioma_filtro = request.args.get('idioma', '').strip().lower()
    agrupar = request.args.get('agrupar', 'false').lower() == 'true'
    lingua_base = request.args.get('lingua_base', 'português').strip().lower()
    idioma_filtro_normalizado = normalizar_idioma(idioma_filtro) if idioma_filtro else ''

    service = get_sheets_service()
    if not service:
        return jsonify({"erro": "Erro de autenticação"}), 500
    try:
        result = service.spreadsheets().values().get(
            spreadsheetId=PLANILHA_ID, range=f"{SHEET_NAME}!A:ZZ"
        ).execute()
        dados_aulas = result.get('values', [])
    except Exception as e:
        logger.error(f"Erro ao ler planilha: {e}")
        return jsonify({"erro": "Erro ao ler dados"}), 500

    if not dados_aulas:
        return jsonify({"aulas": []})

    aulas_processadas = processar_aulas_teste(dados_aulas)
    if idioma_filtro_normalizado:
        aulas_filtradas = [a for a in aulas_processadas if a.get('idioma_meta') == idioma_filtro_normalizado]
    else:
        aulas_filtradas = aulas_processadas

    def montar_aula(aula):
        aula_res = {
            'id': aula['id'], 'nivel': aula['nivel'],
            'idioma': aula.get('idioma_meta', ''), 'familia': aula['familia'],
            'titulo': aula['titulo'], 'secoes': []
        }
        for secao in aula.get('secoes', []):
            tipo = secao['tipo']
            secao_res = {'tipo': tipo, 'audio': secao.get('audio', False), 'duracao': secao.get('duracao', 2)}
            if tipo in ['apresentacao', 'gramatica', 'dialogo']:
                secao_res['texto'] = (secao.get('texto_pt', '') if lingua_base == 'português'
                                      else traduzir_texto(secao.get('texto_pt', ''), lingua_base))
                secao_res['imagens'] = secao.get('imagens', [])
            elif tipo == 'vocabulario':
                palavras = []
                for p in secao.get('palavras', []):
                    pt_traduzido = p['pt'] if lingua_base == 'português' else traduzir_texto(p['pt'], lingua_base)
                    palavras.append({'pt': pt_traduzido, 'alvo': p.get('alvo', '')})
                secao_res['palavras'] = palavras
            elif tipo == 'quiz':
                secao_res['pergunta'] = (secao.get('pergunta', '') if lingua_base == 'português'
                                         else traduzir_texto(secao.get('pergunta', ''), lingua_base))
                secao_res['resposta'] = secao.get('resposta', '')
                secao_res['alternativas'] = secao.get('alternativas', [])
            aula_res['secoes'].append(secao_res)
        aula_res['secoes'].sort(key=lambda s: ORDEM_SECOES.index(s['tipo']) if s['tipo'] in ORDEM_SECOES else 999)
        return aula_res

    aulas_formatadas = [montar_aula(a) for a in aulas_filtradas]

    if agrupar:
        grupos = defaultdict(list)
        for aula in aulas_formatadas:
            grupos[aula['nivel']].append(aula)
        ordem_niveis = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2']
        return jsonify({"grupos": [
            {"nivel": nivel, "aulas": grupos[nivel]}
            for nivel in ordem_niveis if nivel in grupos
        ]})
    return jsonify({"aulas": aulas_formatadas})


@app.route('/api/aulas/<aula_id>', methods=['GET'])
def api_aula_detalhe(aula_id):
    lingua_base = request.args.get('lingua_base', 'português').lower()
    idioma_filtro = request.args.get('idioma', '').strip().lower()
    service = get_sheets_service()
    if not service:
        return jsonify({"erro": "Erro de autenticação"}), 500
    try:
        result = service.spreadsheets().values().get(
            spreadsheetId=PLANILHA_ID, range=f"{SHEET_NAME}!A:ZZ"
        ).execute()
        dados_aulas = result.get('values', [])
    except Exception as e:
        logger.error(f"Erro ao ler planilha: {e}")
        return jsonify({"erro": "Erro ao ler dados"}), 500
    if not dados_aulas:
        return jsonify({"erro": "Nenhuma aula encontrada"}), 404
    aulas_processadas = processar_aulas_teste(dados_aulas)
    aula_encontrada = next((a for a in aulas_processadas if a.get('id') == aula_id), None)
    if not aula_encontrada:
        return jsonify({"erro": "Aula não encontrada"}), 404
    if idioma_filtro:
        if normalizar_idioma(aula_encontrada.get('idioma_meta', '')) != normalizar_idioma(idioma_filtro):
            return jsonify({"erro": "Idioma não corresponde à aula"}), 400

    def traduzir(texto):
        if not texto or not isinstance(texto, str):
            return texto
        return traduzir_texto(texto, lingua_base, 'pt')

    aula_res = {
        'id': aula_encontrada['id'], 'nivel': aula_encontrada['nivel'],
        'idioma': aula_encontrada.get('idioma_meta', ''),
        'familia': aula_encontrada['familia'], 'titulo': aula_encontrada['titulo'],
        'secoes': []
    }
    for secao in aula_encontrada.get('secoes', []):
        tipo = secao['tipo']
        secao_res = {'tipo': tipo, 'audio': secao.get('audio', False), 'duracao': secao.get('duracao', 2)}
        if tipo in ['apresentacao', 'gramatica', 'dialogo']:
            secao_res['texto'] = secao.get('texto_pt', '') if lingua_base == 'português' else traduzir(secao.get('texto_pt', ''))
            secao_res['imagens'] = secao.get('imagens', [])
        elif tipo == 'vocabulario':
            secao_res['palavras'] = [
                {'pt': p['pt'] if lingua_base == 'português' else traduzir(p['pt']), 'alvo': p.get('alvo', '')}
                for p in secao.get('palavras', [])
            ]
        elif tipo == 'quiz':
            secao_res['pergunta'] = secao.get('pergunta', '') if lingua_base == 'português' else traduzir(secao.get('pergunta', ''))
            secao_res['resposta'] = secao.get('resposta', '')
            secao_res['alternativas'] = secao.get('alternativas', [])
        aula_res['secoes'].append(secao_res)
    aula_res['secoes'].sort(key=lambda s: ORDEM_SECOES.index(s['tipo']) if s['tipo'] in ORDEM_SECOES else 999)
    return jsonify({"aula": aula_res})


# ==================== ROTAS DE PERGUNTAS ====================
def _filtrar_itens(tipos, topicos_sel, idiomas_sel, dificuldade):
    itens = cache.get("itens", [])
    if not itens:
        return []
    resultado = []
    for item in itens:
        if item['tipo'] == 'palavra' and 'palavras' not in tipos:
            continue
        if item['tipo'] == 'frase' and 'frases' not in tipos:
            continue
        if topicos_sel:
            if not item.get('topico') or item['topico'] not in topicos_sel:
                continue
        if idiomas_sel and item['idioma'] not in idiomas_sel:
            continue
        if dificuldade in ('facil', 'dificil'):
            if item.get('dificuldade', 'dificil') != dificuldade:
                continue
        if not item.get('pt') or not item.get('estrangeiro'):
            continue
        resultado.append(item)
    return resultado


@app.route('/api/perguntas-padrao', methods=['POST'])
def api_perguntas_padrao():
    """
    Versão simplificada para a aba 'Jogo': sem configuração do usuário.
    Recebe apenas { idioma, nome_jogador? }.
    """
    data = request.json or {}
    idioma = data.get('idioma', '').strip()
    nome_jogador = data.get('nome_jogador', '')
    if not idioma:
        return jsonify({"erro": "Idioma é obrigatório"}), 400
    if not cache.get("itens"):
        return jsonify({"erro": "Nenhum dado carregado. Clique em 'Carregar Palavras' primeiro."}), 400

    # Nível de teclado: automático (virtual para não-ocidentais)
    nivel_teclado = 'facil' if idioma.lower() in IDIOMAS_NAO_OCIDENTAIS else 'facil'

    # Tenta primeiro com dificuldade 'facil'; se não houver, cai para 'todas'
    itens = _filtrar_itens(['palavras', 'frases'], [], [idioma], 'facil')
    dificuldade_usada = 'facil'
    if not itens:
        itens = _filtrar_itens(['palavras', 'frases'], [], [idioma], 'todas')
        dificuldade_usada = 'todas'
    if not itens:
        return jsonify({"erro": f"Nenhum item encontrado para o idioma '{idioma}'."}), 400

    random.shuffle(itens)
    selecionados = itens[:10]
    perguntas = [montar_pergunta(it, 'aleatorio', 'português', nivel_teclado) for it in selecionados]
    return jsonify({
        "perguntas": perguntas,
        "modo": "padrao",
        "idioma": idioma,
        "dificuldade_usada": dificuldade_usada,
        "nivel_teclado": nivel_teclado
    })


@app.route('/api/perguntas', methods=['POST'])
def api_perguntas():
    data = request.json or {}
    tipos_raw = data.get('tipos', ['palavras', 'frases'])
    if isinstance(tipos_raw, str):
        tipos = [t.strip() for t in tipos_raw.split(',')]
    elif isinstance(tipos_raw, list):
        tipos = tipos_raw
    else:
        tipos = ['palavras', 'frases']
    topicos_sel = data.get('topicos', [])
    idiomas_sel = data.get('idiomas', [])
    modo = data.get('modo', 'desafio')
    numero_perguntas = int(data.get('numero_perguntas', 10))
    sentido = data.get('sentido', 'aleatorio')
    nivel_teclado = data.get('nivel_teclado', 'facil')
    dificuldade = data.get('dificuldade', 'todas')  # 'facil', 'dificil', 'todas'
    nome_jogador = data.get('nome_jogador', '')

    lingua_base = 'português'
    if nome_jogador and nome_jogador != 'Anônimo' and hasattr(app, 'linguas_base_cache'):
        pref = app.linguas_base_cache.get(nome_jogador, {})
        lingua_base = pref.get('lingua_base', 'português')

    itens_filtrados = _filtrar_itens(tipos, topicos_sel, idiomas_sel, dificuldade)
    if not itens_filtrados:
        return jsonify({"erro": "Nenhum item encontrado com os filtros selecionados."}), 400

    # Ajuste fino por perfil (mantido igual ao original)
    if nome_jogador and nome_jogador != 'Anônimo' and modo in ['desafio', 'livre']:
        progresso = obter_progresso_jogador(nome_jogador)
        if progresso:
            def get_score(item):
                chave = f"{item['pt']}|{item['idioma']}|{item['tipo']}"
                return progresso.get(chave, {}).get("score", 0)
            itens_filtrados.sort(key=get_score)

    if nome_jogador and nome_jogador != 'Anônimo' and verificar_jogador_iniciante(nome_jogador):
        analise = obter_analise_coletiva()
        dificuldades = analise["dificuldade_itens"]
        def get_dificuldade(item):
            chave = f"{item['pt']}|{item['idioma']}|{item['tipo']}"
            info = dificuldades.get(chave)
            if info:
                return {"fácil": 0, "médio": 1}.get(info["classificacao"], 2)
            return 1
        itens_filtrados.sort(key=get_dificuldade)

    # MODO TREINO (SRS)
    if modo == 'treino':
        if not nome_jogador or nome_jogador == 'Anônimo':
            return jsonify({"erro": "Modo Treino requer login."}), 400
        progresso = obter_progresso_jogador(nome_jogador)
        novos, revisoes, dominados = filtrar_por_srs(itens_filtrados, progresso)
        perguntas_selecionadas = []
        qtd_revisoes = min(len(revisoes), int(numero_perguntas * 0.5))
        if revisoes:
            random.shuffle(revisoes)
            perguntas_selecionadas.extend(revisoes[:qtd_revisoes])
        qtd_novos = min(len(novos), int(numero_perguntas * 0.4))
        if novos:
            random.shuffle(novos)
            perguntas_selecionadas.extend(novos[:qtd_novos])
        faltam = numero_perguntas - len(perguntas_selecionadas)
        if dominados and faltam > 0:
            random.shuffle(dominados)
            perguntas_selecionadas.extend(dominados[:faltam])
        if len(perguntas_selecionadas) < numero_perguntas:
            resto = [i for i in itens_filtrados if i not in perguntas_selecionadas]
            random.shuffle(resto)
            faltam = numero_perguntas - len(perguntas_selecionadas)
            perguntas_selecionadas.extend(resto[:faltam])
        perguntas_selecionadas = perguntas_selecionadas[:numero_perguntas]
        random.shuffle(perguntas_selecionadas)
        perguntas = []
        for item in perguntas_selecionadas:
            p = montar_pergunta(item, sentido, lingua_base, nivel_teclado)
            chave = f"{item['pt']}|{item['idioma']}|{item['tipo']}"
            prog = progresso.get(chave, {})
            p["dominio"] = prog.get("score", 0)
            p["status_dominio"] = classificar_dominio(prog.get("score", 0), prog.get("total_encontros", 0)) if prog else "novo"
            perguntas.append(p)
        return jsonify({
            "perguntas": perguntas, "modo": "treino",
            "stats": {
                "revisoes": min(len(revisoes), qtd_revisoes),
                "novos": min(len(novos), qtd_novos),
                "dominados": min(len(dominados), faltam) if dominados and faltam > 0 else 0
            }
        })

    # MODO POLIGLOTA
    if modo == 'poliglota':
        grupos = defaultdict(list)
        for item in itens_filtrados:
            grupos[(item['pt'], item['tipo'])].append(item)
        conceitos = list(grupos.keys())
        random.shuffle(conceitos)
        if numero_perguntas > len(conceitos):
            return jsonify({"erro": f"Você pediu {numero_perguntas} conceitos, mas só há {len(conceitos)} disponíveis."}), 400
        conceitos_selecionados = random.sample(conceitos, numero_perguntas)
        blocos = []
        for (pt_texto, tipo_conceito) in conceitos_selecionados:
            itens_do_conceito = grupos[(pt_texto, tipo_conceito)]
            itens_por_idioma = {item['idioma']: item for item in itens_do_conceito}
            perguntas_bloco = []
            for idioma in idiomas_sel:
                item = itens_por_idioma.get(idioma)
                if not item:
                    continue
                p = montar_pergunta(item, 'pt_to_idioma', lingua_base, nivel_teclado)
                perguntas_bloco.append(p)
            if perguntas_bloco:
                blocos.append({"conceito": pt_texto, "perguntas": perguntas_bloco})
        return jsonify({"blocos": blocos, "modo": modo})

    # MODOS DESAFIO / LIVRE
    random.shuffle(itens_filtrados)
    if modo == 'desafio':
        if len(itens_filtrados) < 10:
            return jsonify({"erro": f"Modo DESAFIO requer 10 itens, mas só há {len(itens_filtrados)} disponíveis."}), 400
        perguntas_selecionadas = itens_filtrados[:10]
    else:
        if numero_perguntas > len(itens_filtrados):
            return jsonify({"erro": f"Você pediu {numero_perguntas} perguntas, mas só há {len(itens_filtrados)} disponíveis."}), 400
        perguntas_selecionadas = random.sample(itens_filtrados, numero_perguntas)

    perguntas = [montar_pergunta(item, sentido, lingua_base, nivel_teclado) for item in perguntas_selecionadas]

    if nome_jogador and nome_jogador != 'Anônimo':
        progresso = obter_progresso_jogador(nome_jogador)
        for p, item in zip(perguntas, perguntas_selecionadas):
            chave = f"{item['pt']}|{item['idioma']}|{item['tipo']}"
            prog = progresso.get(chave, {})
            p["dominio"] = prog.get("score", 0)
            p["status_dominio"] = classificar_dominio(prog.get("score", 0), prog.get("total_encontros", 0)) if prog else "novo"

    return jsonify({"perguntas": perguntas, "modo": modo})


# ==================== RANKING ====================
@app.route('/api/registrar_pontuacao', methods=['POST'])
def api_registrar_pontuacao():
    return jsonify({"sucesso": registrar_pontuacao(request.json or {})})


@app.route('/api/ranking', methods=['GET'])
def api_ranking():
    idioma_filtro = request.args.get('idioma', '').strip().lower()
    modo_filtro = request.args.get('modo', '').strip().lower()
    periodo_dias = request.args.get('periodo', '')
    try:
        service = get_sheets_service()
        if not service:
            return jsonify({"ranking": []})
        result = service.spreadsheets().values().get(
            spreadsheetId=PLANILHA_ID, range=f"{RANKING_SHEET_NAME}!A:N"
        ).execute()
        values = result.get('values', [])
        if not values:
            return jsonify({"ranking": []})
        if values and values[0][0] == "Data/Hora":
            values = values[1:]
        hoje = datetime.now()
        jogadores = {}
        for row in values:
            if len(row) < 14:
                continue
            data_str = row[0]
            nome = row[1].strip() if len(row) > 1 else 'Anônimo'
            modo = row[2].lower() if len(row) > 2 else ''
            idiomas_str = row[4].lower() if len(row) > 4 else ''
            pontos_str = row[11] if len(row) > 11 else '0'
            perfeicao = row[13] if len(row) > 13 else ''
            if modo_filtro and modo != modo_filtro:
                continue
            if idioma_filtro and idioma_filtro not in idiomas_str:
                continue
            if periodo_dias and periodo_dias != 'todos':
                try:
                    dias = int(periodo_dias)
                    dt_obj = datetime.strptime(data_str.split()[0], "%d/%m/%Y")
                    if (hoje - dt_obj).days > dias:
                        continue
                except Exception:
                    pass
            try:
                pontos = int(pontos_str)
            except Exception:
                pontos = 0
            if nome not in jogadores:
                jogadores[nome] = {'total_pontos': 0, 'partidas': 0, 'perfeicoes': 0}
            jogadores[nome]['total_pontos'] += pontos
            jogadores[nome]['partidas'] += 1
            if perfeicao == 'Sim':
                jogadores[nome]['perfeicoes'] += 1
        ranking_list = [
            {'nome': k, 'total_pontos': v['total_pontos'], 'partidas': v['partidas'], 'perfeicoes': v['perfeicoes']}
            for k, v in jogadores.items()
        ]
        ranking_list.sort(key=lambda x: x['total_pontos'], reverse=True)
        return jsonify({"ranking": ranking_list[:50]})
    except Exception as e:
        logger.error(f"Erro ao ler ranking: {e}")
        return jsonify({"ranking": []})


# ==================== ÁUDIO ====================
@app.route('/api/audio-proxy', methods=['GET'])
def audio_proxy():
    text = request.args.get('text', '').strip()
    lang = request.args.get('lang', 'pt').strip()
    if not text:
        return jsonify({"erro": "Texto não fornecido"}), 400
    lang_code = LANG_MAP.get(lang.lower(), lang.lower())
    logger.info(f"Áudio: lang={lang} → code={lang_code}, texto={text[:60]}...")
    text = text.replace('„', '"').replace('“', '"').replace('‚', "'").replace('‘', "'")
    text = text.replace('—', '-').replace('–', '-').replace('…', '...')
    fallback_codes = [lang_code]
    if lang_code in IDIOMAS_PROBLEMATICOS:
        fallback_codes.extend(IDIOMAS_PROBLEMATICOS[lang_code])
    if 'en' not in fallback_codes:
        fallback_codes.append('en')
    if lang_code == 'pt' and 'pt' not in fallback_codes:
        fallback_codes.append('pt')
    for code in fallback_codes:
        try:
            tts = gTTS(text=text, lang=code, slow=False)
            buf = BytesIO()
            tts.write_to_fp(buf)
            buf.seek(0)
            if buf.getbuffer().nbytes > 100:
                return send_file(buf, mimetype='audio/mpeg')
        except Exception as e:
            logger.warning(f"Falha áudio code={code}: {e}")
            continue
    try:
        text_ascii = unicodedata.normalize('NFKD', text).encode('ASCII', 'ignore').decode('ASCII')
        if text_ascii.strip():
            tts = gTTS(text=text_ascii, lang='en', slow=False)
            buf = BytesIO()
            tts.write_to_fp(buf)
            buf.seek(0)
            if buf.getbuffer().nbytes > 100:
                return send_file(buf, mimetype='audio/mpeg')
    except Exception as e:
        logger.error(f"Falha final áudio: {e}")
    return jsonify({"erro": "Não foi possível gerar áudio"}), 500


# ==================== HISTÓRIAS ====================
@app.route('/api/historia', methods=['GET'])
def api_historia():
    numero = request.args.get('numero', 1, type=int)
    idioma = request.args.get('idioma', 'espanhol').strip().lower()
    IDIOMA_CANONICO = {
        'espanhol': 'espanhol', 'español': 'espanhol', 'spanish': 'espanhol',
        'inglês': 'inglês', 'ingles': 'inglês', 'english': 'inglês',
        'francês': 'francês', 'frances': 'francês', 'french': 'francês',
        'alemão': 'alemão', 'alemao': 'alemão', 'german': 'alemão',
        'italiano': 'italiano', 'italian': 'italiano',
        'russo': 'russo', 'russian': 'russo',
        'árabe': 'árabe', 'arabe': 'árabe', 'arabic': 'árabe',
        'hindi': 'hindi', 'indiano': 'hindi',
        'chinês': 'chinês', 'chines': 'chinês', 'chinese': 'chinês',
        'japonês': 'japonês', 'japones': 'japonês', 'japanese': 'japonês',
        'grego': 'grego', 'greek': 'grego',
        'turco': 'turco', 'turkish': 'turco',
        'holandês': 'holandês', 'holandes': 'holandês', 'dutch': 'holandês',
        'iraniano': 'iraniano', 'persian': 'iraniano', 'farsi': 'iraniano', 'persa': 'iraniano',
        'guarani': 'guarani', 'guaraní': 'guarani',
        'indonésio': 'indonésio', 'indonesio': 'indonésio', 'indonesian': 'indonésio',
        'vietnamita': 'vietnamita', 'vietnamese': 'vietnamita',
        'urdu': 'urdu', 'swahili': 'swahili',
        'hauçá': 'hauçá', 'hausa': 'hauçá',
        'iorubá': 'iorubá', 'ioruba': 'iorubá', 'yoruba': 'iorubá',
        'bengalês': 'bengalês', 'bengali': 'bengalês',
        'coreano': 'coreano', 'korean': 'coreano',
        'português': 'português', 'portugues': 'português'
    }
    LANG_CODE_MAP = {
        'português': 'pt', 'inglês': 'en', 'espanhol': 'es', 'francês': 'fr',
        'alemão': 'de', 'italiano': 'it', 'russo': 'ru', 'árabe': 'ar',
        'hindi': 'hi', 'chinês': 'zh-CN', 'japonês': 'ja', 'grego': 'el',
        'turco': 'tr', 'holandês': 'nl', 'iraniano': 'fa', 'guarani': 'gn',
        'indonésio': 'id', 'vietnamita': 'vi', 'urdu': 'ur', 'swahili': 'sw',
        'hauçá': 'ha', 'iorubá': 'yo', 'bengalês': 'bn', 'coreano': 'ko'
    }
    try:
        service = get_sheets_service()
        if not service:
            return jsonify({"erro": "Erro de autenticação"}), 500
        result = service.spreadsheets().values().get(
            spreadsheetId=PLANILHA_ID, range=f"{HISTORIAS_SHEET}!A:Z"
        ).execute()
        valores = result.get('values', [])
        if not valores:
            return jsonify({"erro": "Aba 'historias' vazia"}), 404
        cabecalho = valores[0]
        colunas_idiomas = {}
        for idx, celula in enumerate(cabecalho):
            nome = str(celula).strip().lower()
            canonico = IDIOMA_CANONICO.get(nome)
            if canonico:
                colunas_idiomas[canonico] = idx
        if not colunas_idiomas:
            for idx, idi in enumerate(cache.get("idiomas", [])):
                canonico = IDIOMA_CANONICO.get(idi.lower(), idi.lower())
                colunas_idiomas[canonico] = idx + 3
        idioma_canonico = IDIOMA_CANONICO.get(idioma, idioma)
        inicio_linha = -1
        titulo = ""
        for i, row in enumerate(valores):
            if len(row) > 2:
                celula = str(row[2]).strip() if row[2] else ""
                if celula and re.match(rf'^{numero}\s*[\-–—\.]', celula):
                    inicio_linha = i
                    titulo = celula
                    break
        if inicio_linha == -1:
            return jsonify({"erro": f"Capítulo {numero} não encontrado"}), 404
        coluna_idx = colunas_idiomas.get(idioma_canonico)
        if coluna_idx is None:
            return jsonify({"erro": f"Idioma '{idioma}' não encontrado"}), 400
        frases = []
        for i in range(inicio_linha + 1, len(valores)):
            row = valores[i]
            if len(row) < 3:
                continue
            pt_texto = str(row[2]).strip() if len(row) > 2 else ""
            if pt_texto and re.match(r'^\d+\s*[\-–—\.]', pt_texto):
                break
            if not pt_texto:
                continue
            texto_alvo = str(row[coluna_idx]).strip() if len(row) > coluna_idx and row[coluna_idx] else ""
            if not texto_alvo:
                continue
            frases.append({"pt": pt_texto, "alvo": texto_alvo})
        if not frases:
            return jsonify({"erro": f"Capítulo {numero} sem frases no idioma {idioma}"}), 404
        proximo = None
        for i in range(inicio_linha + 1, len(valores)):
            row = valores[i]
            if len(row) > 2:
                celula = str(row[2]).strip() if row[2] else ""
                match = re.match(r'^(\d+)\s*[\-–—\.]', celula)
                if match:
                    proximo = int(match.group(1))
                    break
        return jsonify({
            "id": numero, "titulo": titulo, "idioma": idioma_canonico,
            "lang_code": LANG_CODE_MAP.get(idioma_canonico, 'pt'),
            "total_frases": len(frases), "proximo_capitulo": proximo, "frases": frases
        })
    except Exception as e:
        logger.error(f"Erro ao carregar história: {e}")
        return jsonify({"erro": f"Erro: {str(e)}"}), 500


@app.route('/api/historias-disponiveis', methods=['GET'])
def api_historias_disponiveis():
    try:
        service = get_sheets_service()
        if not service:
            return jsonify({"erro": "Erro de autenticação"}), 500
        result = service.spreadsheets().values().get(
            spreadsheetId=PLANILHA_ID, range=f"{HISTORIAS_SHEET}!C:C"
        ).execute()
        valores = result.get('values', [])
        capitulos = []
        for row in valores:
            if row and row[0]:
                match = re.match(r'^(\d+)\s*[\-–—\.]\s*(.+)', row[0].strip())
                if match:
                    capitulos.append({"numero": int(match.group(1)), "titulo": match.group(2).strip()})
        return jsonify({"capitulos": capitulos})
    except Exception as e:
        logger.error(f"Erro ao listar histórias: {e}")
        return jsonify({"erro": str(e)}), 500


# ==================== INICIALIZAÇÃO ====================
def _precarregar():
    try:
        dados_brutos = carregar_planilha(PLANILHA_ID, f"{ORIGINAL_SHEET}!A:Z")
        if not dados_brutos:
            return
        itens, topicos, idiomas = processar_dados(dados_brutos)
        service = get_sheets_service()
        dados_aulas = []
        if service:
            try:
                result = service.spreadsheets().values().get(
                    spreadsheetId=PLANILHA_ID, range=f"{SHEET_NAME}!A:ZZ"
                ).execute()
                dados_aulas = result.get('values', [])
            except Exception as e:
                logger.warning(f"Falha ao pré-carregar aulas: {e}")
        aulas = processar_aulas_teste(dados_aulas) if dados_aulas else []
        cache["itens"] = itens
        cache["topicos"] = topicos
        cache["idiomas"] = idiomas
        cache["aulas"] = aulas
        cache["ultima_atualizacao"] = datetime.now().isoformat()
        logger.info(f"Pré-carregado: {len(itens)} itens, {len(aulas)} aulas")
    except Exception as e:
        logger.error(f"Erro no pré-carregamento: {e}")


_precarregar()

if __name__ == '__main__':
    logger.info("Iniciando servidor Flask...")
    app.run(debug=False, host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))