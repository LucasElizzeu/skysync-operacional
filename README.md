# SkySync

O painel, o mapa e a consulta de voos abrem na última semana completa disponível no SkySync. O seletor **Semana da ANAC** dá acesso ao histórico desde **21 a 27 de setembro de 2026**. O código histórico do exercício do TCC conserva uma escala independente de **23 a 29 de novembro de 2026**, com 259 voos e 192 tripulantes de demonstração em 14 aeroportos.

## Histórico semanal da ANAC

O importador consulta os CSV mensais do Voo Regular Ativo no diretório oficial da ANAC. A partir da semana seguinte à última armazenada, agrupa as etapas de segunda a domingo e inclui todas as semanas completas disponíveis. Quando uma semana atravessa dois meses, o serviço aguarda os dois arquivos. Cada carga é transacional e identificada por período. A tabela de voos, as contagens e o mapa acompanham a seleção. A escala proposta de setembro continua vinculada aos voos e às jornadas daquela semana.

A rotina roda no serviço web do Render e registra a última consulta, o resultado e a próxima semana esperada em `/api/vra/sync-status`. A verificação externa agendada em `.github/workflows/consultar-anac.yml` consulta essa rota às 11h17 UTC (07h17 em Manaus), inclusive quando o serviço está adormecido. Enquanto está ativo, o importador tenta novamente em caso de falha de rede ou arquivo inválido. O histórico conserva os dados já importados durante a espera.

O TXT fornecido em 13/10/2026 define os 97 aeroportos do cadastro. O cruzamento por IATA e UF identificou 96 códigos ICAO. O cadastro preserva LAZ (Bom Jesus da Lapa) com a correspondência em revisão. Consulte **Aeroportos** para pesquisar cidades, UFs e códigos. O mapa mostra os aeroportos com coordenadas confirmadas e permite selecionar suas ligações em **Malha aérea**.

A extração inicial de setembro inclui 16.291 etapas da base mensal Voo Regular Ativo com as duas pontas identificadas no cadastro. A seleção usa o dia da partida prevista, substituído pelo da partida realizada quando a previsão está ausente. Na semana de referência inicial, o painel distingue 15.615 etapas realizadas, 676 canceladas e 89 aeroportos com chegadas ou partidas realizadas. Os horários da base seguem Brasília. O histórico conserva os campos vazios e os códigos de situação, autorização e tipo da linha da fonte. A página **Voos** permite filtrar por dia, aeroporto, empresa, número e situação. [VRA de setembro de 2026](https://sistemas.anac.gov.br/dadosabertos/Voos%20e%20opera%C3%A7%C3%B5es%20a%C3%A9reas/Voo%20Regular%20Ativo%20(VRA)/2026/09%20-%20Setembro/VRA_20269.csv) · [Dicionário da ANAC](https://www.anac.gov.br/acesso-a-informacao/dados-abertos/areas-de-atuacao/voos-e-operacoes-aereas/voo-regular-ativo-vra/62-voo-regular-ativo-vra)

Para reproduzir o recorte, execute `python data/importar_semana.py aeroportos_voos_regulares_brasil.txt VRA_20269.csv`. A aplicação instala o pacote `backend/semana_vra.json.gz` no PostgreSQL em uma transação e verifica os totais por situação. Os hashes SHA-256 dos dois insumos estão em `/api/vra/info`. As versões de escala, o fechamento de Manaus e a auditoria do TCC usam suas próprias tabelas.

## Acesso nesta versão local

O Gestor cadastra uma pessoa em **Tripulantes**, escolhe **Convidar** na linha da matrícula e informa o e-mail. O código individual vale por 48 horas e só pode ser usado uma vez. Emitir outro convite para a matrícula substitui o anterior. A pessoa escolhe **Criar conta → Acesso Tripulante**, informa o mesmo e-mail e o código, e define a senha. Contas do antigo perfil Leitor mantêm o e-mail e a senha e passam a exigir um convite antes de mostrar dados de escala.

Em **Escala proposta**, o Gestor recalcula a distribuição e revisa **Publicar escalas individuais**. A confirmação publica as jornadas da semana ANAC. Em **Tripulantes → Publicar período** é possível registrar uma jornada futura a partir da programação confirmada pela operadora, registrar reserva ou folga e ajustar a apresentação de uma jornada. Cada publicação gera avisos apenas para as matrículas envolvidas. A aplicação usa horários locais de cada aeroporto.

No menu do gestor, **Simulador CP-SAT** permite escolher um voo com equipe na proposta da ANAC e testar um atraso, um cancelamento ou a falta de alguém durante a jornada. Compare a partida, a chegada e a equipe de cada trecho antes e depois. Para testar a substituição quando não houver outra pessoa disponível, marque **Incluir nesta simulação uma reserva de teste**. Cada cálculo usa uma cópia da rotação e termina ao mostrar o resultado. As escalas individuais continuam sob controle do fluxo de publicação.

## Executar no Windows

1. Extraia a pasta inteira do ZIP em um local onde você possa gravar arquivos.
2. Em Windows x64 com Python 3.12 disponível pelo comando `python`, abra **Iniciar SkySync.cmd**.
3. Aguarde a abertura do navegador. No primeiro uso, o inicializador baixa as bibliotecas Python e o PostgreSQL portátil, confere o SHA-256 do pacote e cria o banco. Nas próximas execuções, reutiliza a pasta `.runtime`.
4. Mantenha o terminal aberto durante a apresentação. Pressione **Ctrl+C** nele para encerrar a execução e conservar os dados.

A interface compilada acompanha a entrega em `web/dist`. O endereço padrão é [abrir SkySync neste computador](http://127.0.0.1:8784/).

## Executar com Docker Compose

Com Docker e Compose instalados, abra um terminal na pasta que contém `compose.yaml`.

```sh
docker compose up --build -d
```

O serviço inicia após a verificação de disponibilidade do PostgreSQL. Para encerrar e preservar as publicações no volume, execute `docker compose down`. A variável opcional `SKYSYNC_PORT` define a porta local. Por exemplo, em PowerShell, `$env:SKYSYNC_PORT = "8787"` antes de iniciar disponibiliza a aplicação na porta 8787.

## Contas de demonstração para execução local

| Acesso | E-mail | Senha |
|---|---|---|
| Gestor | `gestor@skysync.demo` | `SkySync@2026` |
| Tripulante · 9101 · Azul (AZU) | `tripulante@skysync.demo` | `SkySync@2026` |
| Tripulante · 9107 · LATAM Brasil (TAM) | `tripulante2@skysync.demo` | `SkySync@2026` |

Nesta cópia, as contas de tripulante foram ativadas por convites individuais em um banco de teste com 12 pessoas. Para reproduzir os exemplos em uma instalação local nova, inicie o servidor e execute `python preparar_teste_local.py` em outro terminal na pasta do projeto. Em instalações novas, o script usa as matrículas geradas pelo cadastro, os voos da semana de setembro e cria uma reserva e uma folga por conta para os dias seguintes. A opção **Contas de demonstração → Preencher credenciais** preenche a primeira conta do perfil escolhido.

A área **Minha escala** mostra a próxima apresentação, a agenda, o histórico individual e as mudanças publicadas, com opção **Já vi**. No cabeçalho, escolha **Claro**, **Escuro** ou **Tema do dispositivo**. A escolha é salva no navegador.

## Referência histórica de cobertura comercial em 2025

O cruzamento identificou **1.114 locais** com evidência de serviço comercial ou indício de táxi-aéreo, nas 27 UFs. Entre os **833 aeroportos e aeródromos de asa fixa**, 414 têm evidência comercial direta e 419 aparecem somente pelo cruzamento do serviço N com o registro TPX da aeronave. O total de locais inclui ainda 281 helipontos ou helideques e 0 instalações de tipo a confirmar. A escala fictícia utiliza 14 aeroportos.

O RIMA teve 60 aeroportos informantes no ano. A consolidação separou 61 indicativos pendentes de confirmação cadastral ou nacional, além de 10 valores domésticos inválidos ou genéricos. A tabela inclui 142 locais sem coordenadas confirmadas. O processamento preservou à parte 12.751 registros de movimentos N sem corroboração de táxi-aéreo.

O acervo anual de 2025 sustenta o cruzamento cadastral por IATA e UF. As consultas históricas de compatibilidade continuam disponíveis em `/api/coverage`.

As etapas básicas da ANAC registraram **959.037 etapas com pelo menos uma ponta no Brasil e 176 aeroportos brasileiros** nas competências de 2025. A classificação por grupo distingue regular e não regular. O grupo não regular pode incluir fretamentos. O RIMA complementa a pesquisa com códigos específicos de fretamento, carga e movimentos reportados nas duas pontas. Os extratos mantêm os contadores por fonte, pois uma etapa pode aparecer em mais de um informe. [Dados Estatísticos da ANAC](https://www.anac.gov.br/acesso-a-informacao/dados-abertos/areas-de-atuacao/voos-e-operacoes-aereas/dados-estatisticos-do-transporte-aereo/48-dados-estatisticos-do-transporte-aereo) · [Metadados do RIMA](https://www.gov.br/anac/pt-br/acesso-a-informacao/dados-abertos/areas-de-atuacao/operador-aeroportuario/dados-de-movimentacao-aeroportuaria/metadados-operador-aeroportuario-dados-de-movimentacao-aeroportuaria)

**Limite dos fretamentos.** A declaração estatística dispensa as empresas de táxi-aéreo. O RIMA cobre operadores aeroportuários informantes e permite observar também contrapartes declaradas. Fretamentos entre locais fora dessa rede podem ficar ausentes. Para a categoria que mistura aviação executiva e táxi-aéreo, a classificação exige evidência complementar da matrícula no RAB do mês. A categoria cadastral indica o serviço possível e não comprova o contrato individual. Identificadores ambíguos, serviços sem evidência comercial suficiente e cadastros sem movimento ficam fora do total confirmado. [Resolução ANAC nº 191/2011, art. 1º, § 3º](https://www.anac.gov.br/assuntos/legislacao/legislacao-1/resolucoes/resolucoes-2011/resolucao-no-191-de-16-06-2011)

Os cadastros da ANAC disponíveis em novembro de 2026 e a base aeronáutica AIXM do DECEA complementam os movimentos de 2025 com CIAD, tipo, município, UF e coordenadas. O ano da operação provém da base de movimentos. Os indicativos de um mesmo local são agrupados por CIAD confirmado. As categorias “só carga” e “só fretamento” descrevem a evidência classificável das fontes consultadas. Os arquivos intermediários agregados e a lista de contrapartes domésticas pendentes ficam em `backend/`. Os dados brutos de matrícula não acompanham a entrega.

## Arquitetura e regras

- **React e TypeScript** implementam a interface em português, os temas claro e escuro, os formulários e as tabelas com paginação no servidor. A interface e a API compartilham a mesma origem.
- **Python, FastAPI e PostgreSQL** mantêm contas, sessões, catálogo, cenário de trabalho, publicações imutáveis e auditoria somente de acréscimo. O banco armazena hashes de senha obtidos com scrypt. O cookie de sessão é HttpOnly e SameSite=Strict. A configuração local atende na interface de loopback. Um serviço em rede requer HTTPS e `COOKIE_SECURE=1`.
- **NetworkX MultiDiGraph** representa aeroportos como vértices e cada voo como uma aresta dirigida com janela temporal. A disrupção identifica os voos diretamente atingidos. A propagação de horários percorre as rotações relacionadas.
- **OR-Tools CP-SAT** escolhe tripulantes habilitados para as rotações afetadas. A função objetivo pondera voos descobertos, trocas em relação à alocação anterior e minutos individuais acima da escala original. O demonstrador planeja uma rotação fechada por pessoa e por dia, com retorno à base. O painel informa o tempo limite, a semente, os processos paralelos e a tolerância configuráveis. Entradas e parâmetros idênticos permitem recuperar uma proposta aberta em cache.
- **Validação independente** verifica a escala completa após o cálculo, após um ajuste e antes da publicação. A transação de publicação bloqueia o cenário, confere sua revisão e grava a nova versão, a referência vigente, o tratamento das disrupções e a auditoria. Um erro desfaz a transação inteira.
- **Configuração versionada** em `backend/rules.json` reúne limites de jornada, repouso, pousos, voo acumulado e parâmetros internos da companhia. Os horários exibidos na interface usam Manaus; a verificação da faixa diurna usa o fuso do aeroporto.

O recorte acadêmico usa tripulação simples, jatos domésticos, operação diurna e históricos fictícios de horas e folgas. O validador verifica folgas protegidas, repouso prévio e a quantidade mensal registrada. A avaliação integral de uma operação real exigiria o mês completo, o histórico de aclimatação, trabalho noturno, sobreaviso, reserva e os procedimentos aprovados do operador. [Lei nº 13.475/2017](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2017/lei/l13475.htm) · [RBAC nº 117, Emenda 01](https://pergamum.anac.gov.br/pergamum/vinculos/RBAC117EMD01.pdf)

## Importações

### Escala proposta sobre os voos da ANAC

Em **Escala proposta**, consulte o planejamento do SkySync para as etapas realizadas de 21 a 27 de setembro de 2026 e filtre por aeroporto e cobertura. O Gestor pode consultar a equipe de cada voo, filtrar por matrícula e recalcular a distribuição após atualizar o cadastro. O Tripulante consulta as próprias jornadas publicadas em **Minha escala**.

Cada equipe reúne um comandante, um copiloto e quatro profissionais de cabine da mesma companhia e base. A companhia fica vinculada à matrícula em todas as jornadas. O cálculo compara cinco estratégias de seleção de jornadas com duas a quatro etapas e retorno à base. Considera conexão mínima de 30 minutos, descanso de 12 horas, até 8 horas de voo e 9 horas de jornada por rotação, uma jornada por dia, cinco jornadas e 44 horas de jornada por semana. O PostgreSQL conserva a distribuição anterior a cada revisão. A escala efetivamente cumprida depende dos registros da operadora.

### Carga de arquivos

No perfil Gestor, abra **Tripulantes → Cadastrar tripulante** e informe nome, sobrenome, cargo, companhia operadora, base e situação. Ao salvar, o SkySync atribui uma matrícula aleatória de oito dígitos e mostra a linha do novo tripulante para gerar o convite. Para cadastrar várias pessoas, use **Importar em lote → Validar arquivo**. O TXT aceita o cabeçalho `ID | Nome | Sobrenome | Cargo | Base | Status | Companhia` com o código ICAO da operadora. Arquivos antigos com seis colunas continuam aceitos. Para completar um cadastro pendente, use **Vincular companhia** na linha da matrícula. Esse vínculo retira jornadas anteriores com trechos incompatíveis e registra a alteração no histórico individual. Recalcule e publique a proposta para distribuir as novas jornadas.

Na versão histórica do exercício, a tela de importação oferecia aeroportos, voos, tripulantes ou escalas, selecione CSV ou JSON e use **Usar exemplo** para ver o formato. Arquivos CSV usam vírgula como separador e cabeçalho na primeira linha. Listas e objetos em campos CSV usam JSON, com o escape padrão de aspas de CSV. JSON usa uma lista de objetos.

A prévia exibe até cinco registros válidos e informa a linha e o motivo de cada rejeição. A confirmação aplica o lote completo ao cenário de trabalho. Uma nova publicação exige revisão. No intercâmbio, horários de voos usam minutos desde **23/11/2026 às 00h00 em Manaus**. No formulário de edição, o mesmo valor é selecionado por dia e horário.

## Desempenho medido

| Configuração | Voos / tripulantes | Primeira solução | Tempo total do cálculo | CPU | RSS | Energia estimada |
|---|---|---:|---:|---:|---:|---:|
| Subgrafo impactado | 259 / 192 | 0,118 s | 0,119 s | 0,062 s | 105,5 MiB | 0,000260 Wh |
| Subgrafo impactado | 518 / 384 | 0,251 s | 0,252 s | 0,203 s | 108,9 MiB | 0,000846 Wh |
| Malha completa | 259 / 192 | 1,186 s | 1,193 s | 0,922 s | 125,7 MiB | 0,003841 Wh |

Na execução registrada, a instância de referência alcançou a primeira solução em 0,118 s e terminou com desvio de 0,0% em relação ao limite do solver. As metas do estudo são 60 s para a primeira solução e 300 s para solução ótima ou com desvio de até 5%. Na instância com o dobro dos voos e tripulantes, o tempo total foi 0,252 s. Cada instância mantém o mesmo catálogo oficial e usa as mesmas 14 localidades na semana fictícia.

O cálculo sobre o subgrafo e o cálculo sobre a malha semanal inteira alcançaram o mesmo objetivo (3.968 pontos). A redução estimada de energia nesta comparação foi 93,2%. Trata-se de uma execução local por configuração e de uma estimativa baseada em CPU.

A memória é a maior RSS amostrada no processo durante o cálculo. A energia resulta de **tempo de CPU × 15 W ÷ 3.600**, em Wh. A potência de 15 W é uma hipótese do experimento. Os tempos e a memória são medidos; o consumo elétrico é estimado. Os dados completos, parâmetros, plataforma e limites inferiores do solver estão em `benchmark.json`. Para repetir, execute `python benchmark.py` no ambiente do back-end.

## Verificação e desenvolvimento

Os parágrafos a seguir documentam medições das versões anteriores.

Os 35 testes de cadastro, permissões, regras, malha, cobertura, semana da ANAC e API passaram com PostgreSQL. Os casos incluem transição entre arquivos mensais, recuperação após falha de importação, cadastro manual, matrícula duplicada, escrita recusada ao Leitor, proteção dos dados individuais, preservação de propostas anteriores, exportações, ajuste inválido, timeout e reversão integral da publicação quando a auditoria falha.

Na versão anterior à integração VRA, o fluxo do fechamento foi percorrido no Chromium com teclado e viewport de 390 × 844. O teste abriu a publicação com outra conta, pesquisou SS1000 e consultou as evidências de um aeródromo com carga. O teste de interface registrou zero erros JavaScript e zero violações detectadas por axe-core nas sete combinações de tela e tema examinadas. Esse ensaio automatizado cobre parte dos critérios WCAG 2.2 AA. A avaliação com leitores de tela reais e a pesquisa de usabilidade SUS continuam abertas.

Em dez consultas HTTP locais por rota, o maior tempo observado entre painel do Leitor, voos filtrados, versões, períodos, busca de fretamentos e pontos do mapa por UF foi de 0,629 s. A meta de consulta da documentação é de 2 s. O teste mede a resposta da API na máquina da apresentação.

Para executar o back-end sem o inicializador, use Python 3.12, instale `backend/requirements.txt`, configure `DATABASE_URL` com a conexão de um banco PostgreSQL disponível e inicie a partir desta pasta.

```sh
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8784
```

Para editar a interface, execute `npm ci` e `npm run dev` em `web/` com Node.js 22 ou superior. O servidor de desenvolvimento encaminha `/api` à porta 8784. O comando `npm run build` verifica os tipos e recompila `web/dist`.

Os testes executam com `python -m pip install pytest==8.4.1 httpx==0.28.1` e `python -m pytest -q`. Defina `TEST_DATABASE_URL` para incluir a integração com PostgreSQL. Cada teste de API cria um esquema temporário próprio e o remove ao terminar.

Para reproduzir o catálogo, use os extratores de `data/` e depois `python data/compilar_cobertura.py`. Execute primeiro `atualizar_aerodromos.py` (dependência de geração `tzfpy==2.1.2`) e `atualizar_operacoes.py`, depois `atualizar_fretamentos.py`. Os três extratores aceitam `--help` e registram a procedência das extrações. A consolidação usa os três extratos JSON incluídos, gera `backend/cobertura_2025.json` e atualiza as camadas cartográficas locais. Ao alterar as fontes, recompile a interface para incorporar os novos mapas.

