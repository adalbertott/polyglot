let estadoJogo = {
    perguntas: [],
    atual: 0,
    acertos: 0,
    erros: 0,
    pontos: 0,
    aguardandoResposta: true,
    erradas: []  // Armazena perguntas erradas para repetir
};

let audioContext = null;
let audioElement = document.getElementById('audioPlayer');

function tocarAudio(tipo, texto, idioma) {
    // Usa o proxy do backend para evitar CORS
    let url;
    if (tipo === 'estrangeiro') {
        url = `/audio-proxy?url=${encodeURIComponent(obterAudioUrl(texto, idioma))}`;
    } else {
        url = `/audio-proxy?url=${encodeURIComponent(obterAudioUrl(texto, 'português'))}`;
    }
    
    audioElement.src = url;
    audioElement.play().catch(e => console.log('Erro ao tocar áudio:', e));
}

function obterAudioUrl(texto, idioma) {
    const langMap = {
        'português': 'pt', 'portugues': 'pt',
        'inglês': 'en', 'ingles': 'en',
        'espanhol': 'es',
        'francês': 'fr', 'frances': 'fr'
    };
    const lang = langMap[idioma.toLowerCase()] || 'pt';
    return `https://translate.google.com/translate_tts?ie=UTF-8&q=${encodeURIComponent(texto)}&tl=${lang}&client=tw-ob`;
}

async function atualizarDados() {
    const planilhaId = document.getElementById('planilhaId').value;
    if (!planilhaId) {
        alert('Digite o ID da planilha Google Sheets');
        return;
    }
    
    document.getElementById('status').innerHTML = '⏳ Carregando dados da planilha...';
    
    try {
        const response = await fetch('/api/atualizar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ planilha_id: planilhaId })
        });
        
        const data = await response.json();
        
        if (response.ok) {
            document.getElementById('status').innerHTML = `✅ ${data.total_itens} itens carregados (${data.ultima_atualizacao})`;
            
            // Atualiza select de tópicos
            const topicosSelect = document.getElementById('topicos');
            topicosSelect.innerHTML = '<option value="todos">Todos os tópicos</option>';
            data.topicos.forEach(t => {
                const option = document.createElement('option');
                option.value = t;
                option.textContent = t;
                topicosSelect.appendChild(option);
            });
            
            // Detecta idiomas únicos dos itens
            const idiomasSet = new Set();
            const itens = data.itens || [];
            itens.forEach(item => idiomasSet.add(item.idioma));
            const idiomasSelect = document.getElementById('idiomas');
            idiomasSelect.innerHTML = '<option value="todos">Todos os idiomas</option>';
            idiomasSet.forEach(idioma => {
                const option = document.createElement('option');
                option.value = idioma;
                option.textContent = idioma.charAt(0).toUpperCase() + idioma.slice(1);
                idiomasSelect.appendChild(option);
            });
        } else {
            document.getElementById('status').innerHTML = `❌ Erro: ${data.erro}`;
        }
    } catch (error) {
        document.getElementById('status').innerHTML = `❌ Erro de conexão: ${error.message}`;
    }
}

async function iniciarJogo() {
    const tipos = Array.from(document.querySelectorAll('.tipo:checked')).map(cb => cb.value);
    const topicosSelect = document.getElementById('topicos');
    const topicos = Array.from(topicosSelect.selectedOptions).map(opt => opt.value);
    const topicosFiltro = topicos.includes('todos') ? [] : topicos;
    
    const idiomasSelect = document.getElementById('idiomas');
    const idiomas = Array.from(idiomasSelect.selectedOptions).map(opt => opt.value);
    const idiomasFiltro = idiomas.includes('todos') ? [] : idiomas;
    
    document.getElementById('status').innerHTML = '⏳ Gerando perguntas...';
    
    try {
        const response = await fetch('/api/perguntas', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                tipos: tipos,
                topicos: topicosFiltro,
                idiomas: idiomasFiltro
            })
        });
        
        const data = await response.json();
        
        if (response.ok) {
            estadoJogo.perguntas = data.perguntas;
            estadoJogo.atual = 0;
            estadoJogo.acertos = 0;
            estadoJogo.erros = 0;
            estadoJogo.pontos = 0;
            estadoJogo.aguardandoResposta = true;
            estadoJogo.erradas = [];
            
            document.getElementById('jogoArea').style.display = 'block';
            document.getElementById('acertos').textContent = '0';
            document.getElementById('erros').textContent = '0';
            document.getElementById('pontos').textContent = '0';
            document.getElementById('totalPerguntas').textContent = estadoJogo.perguntas.length;
            
            mostrarPergunta();
            document.getElementById('status').innerHTML = `🎮 Jogo iniciado! ${estadoJogo.perguntas.length} perguntas`;
        } else {
            alert(data.erro);
            document.getElementById('status').innerHTML = `❌ ${data.erro}`;
        }
    } catch (error) {
        alert('Erro ao iniciar jogo: ' + error.message);
    }
}

function mostrarPergunta() {
    if (estadoJogo.atual >= estadoJogo.perguntas.length) {
        finalizarJogo();
        return;
    }
    
    const pergunta = estadoJogo.perguntas[estadoJogo.atual];
    document.getElementById('perguntaAtual').textContent = estadoJogo.atual + 1;
    document.getElementById('perguntaTexto').textContent = pergunta.estrangeiro;
    document.getElementById('respostaInput').value = '';
    document.getElementById('feedback').innerHTML = '';
    document.getElementById('feedback').className = 'feedback';
    document.getElementById('gabarito').innerHTML = '';
    document.getElementById('respostaInput').disabled = false;
    document.getElementById('respostaInput').focus();
    estadoJogo.aguardandoResposta = true;
    
    // Atualiza barra de progresso
    const progresso = ((estadoJogo.atual) / estadoJogo.perguntas.length) * 100;
    document.getElementById('progressFill').style.width = progresso + '%';
    
    // Armazena áudios para uso rápido
    window.perguntaAtual = pergunta;
}

function conferirResposta() {
    if (!estadoJogo.aguardandoResposta) return;
    
    const resposta = document.getElementById('respostaInput').value.trim().toLowerCase();
    const gabarito = window.perguntaAtual.pt.toLowerCase();
    
    // Normalização simples
    const normalizar = (s) => s.normalize("NFD").replace(/[\u0300-\u036F]/g, "");
    const respostaNorm = normalizar(resposta);
    const gabaritoNorm = normalizar(gabarito);
    
    const acertou = respostaNorm === gabaritoNorm;
    
    if (acertou) {
        estadoJogo.acertos++;
        estadoJogo.pontos += 10;
        document.getElementById('feedback').innerHTML = '✅ Correto! +10 pontos';
        document.getElementById('feedback').className = 'feedback correct';
        estadoJogo.aguardandoResposta = false;
        
        // Avança para próxima pergunta após 1 segundo
        setTimeout(() => {
            estadoJogo.atual++;
            mostrarPergunta();
        }, 1000);
    } else {
        estadoJogo.erros++;
        estadoJogo.pontos = Math.max(0, estadoJogo.pontos - 5);
        document.getElementById('feedback').innerHTML = `❌ Errado! A resposta correta é: "${gabarito}"`;
        document.getElementById('feedback').className = 'feedback incorrect';
        document.getElementById('gabarito').innerHTML = `🔊 <a href="#" onclick="tocarAudio('estrangeiro', '${window.perguntaAtual.estrangeiro}', '${window.perguntaAtual.idioma}')">Ouvir novamente</a>`;
        
        // Adiciona à lista de erradas para repetir
        estadoJogo.erradas.push({
            ...window.perguntaAtual,
            tentativas: (window.perguntaAtual.tentativas || 0) + 1
        });
        
        estadoJogo.aguardandoResposta = false;
        
        // Aguarda 1.5 segundos e mostra a mesma pergunta (modo desafio: repete até acertar)
        setTimeout(() => {
            // Mesma pergunta, não avança
            mostrarMesmaPergunta();
        }, 1500);
    }
    
    document.getElementById('acertos').textContent = estadoJogo.acertos;
    document.getElementById('erros').textContent = estadoJogo.erros;
    document.getElementById('pontos').textContent = estadoJogo.pontos;
}

function mostrarMesmaPergunta() {
    const pergunta = estadoJogo.perguntas[estadoJogo.atual];
    document.getElementById('perguntaTexto').textContent = pergunta.estrangeiro;
    document.getElementById('respostaInput').value = '';
    document.getElementById('feedback').innerHTML = '';
    document.getElementById('feedback').className = 'feedback';
    document.getElementById('gabarito').innerHTML = '';
    document.getElementById('respostaInput').disabled = false;
    document.getElementById('respostaInput').focus();
    estadoJogo.aguardandoResposta = true;
    
    window.perguntaAtual = pergunta;
}

function finalizarJogo() {
    let mensagem = `🏁 Desafio concluído!\n✅ Acertos: ${estadoJogo.acertos}\n❌ Erros: ${estadoJogo.erros}\n🎯 Pontuação final: ${estadoJogo.pontos}`;
    
    if (estadoJogo.erradas.length > 0) {
        mensagem += `\n\n📚 Palavras que você errou (repita para praticar):\n`;
        const palavrasUnicas = [...new Map(estadoJogo.erradas.map(e => [e.pt, e])).values()];
        palavrasUnicas.forEach(e => {
            mensagem += `- ${e.pt} (${e.estrangeiro})\n`;
        });
    }
    
    alert(mensagem);
    
    // Opção de reiniciar
    if (confirm('Deseja iniciar um novo desafio?')) {
        iniciarJogo();
    } else {
        document.getElementById('jogoArea').style.display = 'none';
    }
}

function reiniciarJogo() {
    if (confirm('Reiniciar desafio? Você perderá o progresso atual.')) {
        iniciarJogo();
    }
}

function showHelp() {
    alert('Como obter o ID da planilha:\n\n1. Abra sua planilha no Google Sheets\n2. A URL será algo como:\n   https://docs.google.com/spreadsheets/d/1ABCxyz.../edit\n3. O ID é a parte entre /d/ e /edit\n4. Copie e cole no campo acima');
}

// Permite enviar com Enter
document.getElementById('respostaInput')?.addEventListener('keypress', function(e) {
    if (e.key === 'Enter') conferirResposta();
});