# API — Azure DevOps Stage Provisioner (Classic Releases) — Requirements (Clean)

**Versão:** 1.1.0 (aligned to code)  
**Data:** 2026-01-29  
**Objetivo:** Expor uma API Python que **provisiona (ou garante) um stage** em **pipelines de Release clássicos** no **Azure DevOps Server 2020 (on‑premises)**, clonando como base o stage **DEV**, aplicando **Artifact Filters por branch**, criando **branch** no repositório, e criando (ou garantindo) **Variable Group** para o squad.

> Nota de versionamento: o código permite sobrescrever `API_VERSION` via variável de ambiente; o default no `.env.example`/`Settings` está em `1.0.0`, embora o changelog do repositório marque a release como `1.1.0`.


---

## 1. Escopo

Para **cada pipeline** informado:
1) Garantir que exista o **branch** `<branch_name>` no repo do pipeline (criado a partir de `main`, com fallback para `master`).  
2) Garantir que exista o **Variable Group** do squad `<environment_name>` (cópia do `DEV`), com retorno explícito de `missing_secrets[]`.  
3) Garantir que exista um **stage** com nome igual ao `<environment_name>` (que é o `squad_name`) no Release Definition, baseado no stage `DEV`, com:
   - **Pre‑deployment condition:** *After release*  
   - **Artifact filters:** `Build branch = <branch_name>` (conforme comportamento suportado pelo UI).

**Fora do escopo:** YAML pipelines, Environments (do recurso “Environments”), approvals/gates customizados fora do clone de `DEV`, e inferência “mágica” de secrets.

---

## 2. Premissas e Restrições (Azure DevOps Server 2020)

- O Azure DevOps Server 2020 suporta APIs REST **até a versão 6.0** (não 7.x).   
- Em ambientes on‑premises, o host costuma ser único (ex.: `https://mytfsserver/DefaultCollection/.../_apis/...`) — sem necessidade de `vsrm.dev.azure.com`.   
- Valores de variáveis **secret** em Variable Groups **não são retornados pela API** (vêm como `null` quando `isSecret=true`).   

---

## 3. Naming & Normalização

### 3.1 Environment (Stage) name
- `environment_name` **é o próprio** `squad_name` (1:1).
- Nome do stage criado/garantido: **exatamente** `environment_name` (preservar maiúsculas/minúsculas do request).

### 3.2 Branches
- `branch_name`: branch alvo do squad (ex.: `feature/squadauto`).
- Branch “fonte” para criar:
  - tentar `refs/heads/main`; se não existir, tentar `refs/heads/master`; senão falhar.

### 3.3 Variable Groups (padrão obrigatório)
- `pipelines` deve manter o padrão de nomes como: `["FINANCEIRO.PAGAMENTOS.API.APP-5855"]`
- **Validações aplicadas no código:**
  - Lista obrigatória com **1 a 50** itens.
  - **Sem duplicidades** (case-sensitive) — duplicados geram `400 VALIDATION_ERROR`.
  - Cada pipeline deve obedecer ao regex (mesmo do validator do backend):
    - `^[A-Z][A-Za-z0-9_]*\.[A-Z][A-Za-z0-9_]*\.[A-Z][A-Za-z0-9_]*\.APP-\d+$`
    - Ex.: `FINANCEIRO.PAGAMENTOS.API.APP-5855`
- Extrair (para derivar Variable Groups) a partir do **primeiro pipeline** da lista:
  - `SISTEMA = pipelines[0].split(".")[0]`
  - `MODULO = pipelines[0].split(".")[1]`
  - `prefixo = "{SISTEMA}-{MODULO}"`
- Nomes:
  - `VG_DEV = "VG-{prefixo}.DEV"`
  - `VG_SQUAD = "VG-{prefixo}.{ENV}"`, onde `ENV = environment_name.upper().replace(" ", "")`

---

## 4. Modos de Idempotência (por pipeline)

O request pode informar **mode por pipeline**:

- `ensure` (padrão):  
  - Se o stage já existe → **não falha**; garante ao menos os mínimos (branch filter + After release + VG link), sem “montar do zero”.
- `fail_if_exists`:  
  - Se o stage já existe → falhar o pipeline (resultado `failed` para aquele pipeline).
- `replace`:  
  - Se o stage já existe → substitui pelo clone de `DEV` (mantendo rank/ordem conforme estratégia definida) e re‑aplica filtros.

> O `mode` é **opcional** e assume valores padrão quando ausente.

---

## 5. Contrato HTTP (nossa API)

### 5.1 Endpoint
`POST /environments`

### 5.2 Request (resumo)
Campos:
- `environment_name` (string, required) — **squad_name**
- `branch_name` (string, required)
- `pipelines` (string[], required)
- `mode` (optional) — modo default para todos
- `pipeline_modes` (optional) — overrides por pipeline (as chaves **devem** existir em `pipelines[]`, senão retorna `400 VALIDATION_ERROR`)

### 5.3 Response (sempre 200 para execução)
- Sempre responder `200` com:
  - `status`: `success | partial_success | failed`
  - `results[]`: resultado por pipeline
  - Campos adicionais (conforme implementado):
    - `environment_name`, `branch_name`
    - `total_pipelines`, `successful`, `failed`
    - `variable_group` (opcional) com `name`, `created`, `copied_from`, `missing_secrets`
    - `created_at` (UTC, ISO 8601)


> Erros de validação de payload (schema) podem retornar `400`.

---

## 6. Fluxo Detalhado (por pipeline)

### 6.1 Resolver Release Definition
1) Buscar o Release Definition pelo **nome** informado em `pipelines[i]`.
2) Resolver o `definitionId`.
3) **Sempre** iniciar por `GET` do Release Definition mais recente e só então aplicar alterações (evitar “monta do zero”).  
   - Atualizações são feitas via `PUT` do Release Definition completo, preservando campos não alterados.   

### 6.2 Descobrir Artifact Alias e filtro suportado (branch)
- O filtro “Build branch = <branch>” em Releases clássicos é representado por um `condition` do tipo `"artifact"` no environment.
- A estrutura aplicada no código é:
  - `conditionType = "artifact"`
  - `name = <artifactAlias>`
  - `value = "{\"sourceBranch\":\"<branch_name>\",\"tags\":[],\"useBuildDefinitionBranch\":false,\"createReleaseOnBuildTagging\":false}"` (JSON serializado)
- **Como o código resolve `artifactAlias`:**
  - Lê `ReleaseDefinition.artifacts`.
  - Usa **o primeiro artifact** (`artifacts[0].alias`).
  - Se houver **mais de um artifact**, registra warning e ainda usa o primeiro.
  - Se **não houver artifacts** ou o artifact **não tiver alias**, a operação do pipeline falha (retornado no `results[]`).

> Observação: o código **não** infere o alias a partir do stage `DEV` (conditions) — ele usa o alias do `ReleaseDefinition.artifacts`.

### 6.3 Criar/Garantir Branch
1) **Resolver o repositório**:
   - O código assume a convenção: **nome do repositório == nome do pipeline**.
   - Busca em `GET git/repositories` e faz match **exato** por `name`.
2) Verificar se `refs/heads/<branch_name>` existe.
3) Se não existir:
   - obter `objectId` do `refs/heads/main`; se não existir, tentar `refs/heads/master`
   - se nenhum existir → falhar com `BASE_BRANCH_NOT_FOUND`
   - criar `refs/heads/<branch_name>` apontando para o `objectId` do branch fonte (via operação de “refs update”).

### 6.4 Criar/Garantir Variable Group
1) Localizar `VG_DEV`.
2) Localizar `VG_SQUAD`.
3) Se `VG_SQUAD` não existir:
   - copiar todas variáveis **não secret** do `VG_DEV`
   - para cada variável `isSecret=true` do `VG_DEV`, criar placeholder **sem valor** e adicionar o nome em `missing_secrets[]`
4) Se `VG_SQUAD` já existir: o código **reutiliza** o grupo (não faz merge/atualização) e retorna `missing_secrets=[]`.

### 6.5 Criar/Garantir Stage
1) Verificar se stage `environment_name` já existe.
2) Aplicar comportamento por `mode`.
3) Configurações mínimas obrigatórias:
   - Pre-deployment conditions: **After release**
   - Artifact filter habilitado: `Build branch = branch_name`
   - Variable Group: incluir `VG_SQUAD` no environment (via `variableGroups` do environment).   
4) Persistir alterando o Release Definition via `PUT` (com revision compatível).

---

## 7. Resposta por pipeline (modelo)

Cada item em `results[]` deve conter:
- `pipeline` (string)
- `status`: `success | failed`
- `effective_mode`
- `already_existed` (opcional): flags para `stage`, `branch`, `variable_group`
- `missing_secrets[]` (opcional): lista de chaves secret que exigem preenchimento manual
- `errors[]` (se houver)

---

## 8. Autenticação

- Usar **PAT** (Personal Access Token) via HTTP Basic:
  - `Authorization: Basic base64(":<PAT>")`
- O PAT precisa ter permissões compatíveis (Release, Variable Groups e Repos).

---

## 9. Pontos de Qualidade (não funcionais)

- **Robustez:** evitar corromper Release Definition (alterar somente o necessário).
- **Concorrência:** se houver alteração concorrente, re‑`GET` e re‑`PUT` (otimistic concurrency via `revision`).
- **Logs:** registrar IDs (definitionId, environmentId, variableGroupId) e ações (created/reused/replaced).
