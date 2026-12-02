# Migração para PyTorch CPU no workspace (`pyproject.toml` + `uv.lock`)

Data: 2026-12-02  
Autorização: delegação do humano registrada em `tarefas/T-033.md` (`msg_6ddd7b3084cf`).  
Motivação: a VM de produção não possui GPU (ADR-0019); o `uv.lock` anterior puxava 19 pacotes CUDA 13 / `triton` desnecessários.

## Alteração em `pyproject.toml`

- Adicionado índice explícito `pytorch-cpu` (`https://download.pytorch.org/whl/cpu`, `explicit = true`).
- Configurado `[tool.uv.sources]` direcionando exclusivamente `torch` e `torchvision` para `index = "pytorch-cpu"`.
- Mantido `exclude-newer = "7 days"` (ADR-0007).
- Adicionado grupo `pytorch-cpu = ["torch==2.15.0", "torchvision==0.29.2"]` em `[dependency-groups]` para que o `uv` aplique `[tool.uv.sources]` às dependências transitivas (`docling` / `sentence-transformers`) sem alterar nenhum `pyproject.toml` de pacote interno.

## Diff resumido do `uv.lock`

Executado `uv lock --upgrade-package torch --upgrade-package torchvision` (`Resolved 243 packages`, antes `260`):

- **Removidos (19 pacotes CUDA/triton)**:
  - `cuda-bindings v13.5.0`, `cuda-pathfinder v1.9.0`, `cuda-toolkit v13.2.2`, `triton v3.9.0`
  - `nvidia-cublas v13.4.1.3`, `nvidia-cuda-cccl v13.3.5.0.6`, `nvidia-cuda-cupti v13.2.86`, `nvidia-cuda-nvrtc v13.2.86`, `nvidia-cuda-runtime v13.2.86`, `nvidia-cudnn-cu13 v9.26.0.51`, `nvidia-cufft v12.2.0.57`, `nvidia-cufile v1.17.1.22`, `nvidia-cusolver v12.2.0.11`, `nvidia-cusparse v12.7.10.12`, `nvidia-cusparselt-cu13 v0.8.1`, `nvidia-nccl-cu13 v2.30.7`, `nvidia-nvjitlink v13.5.37`, `nvidia-nvshmem-cu13 v3.7.2`, `nvidia-nvtx v13.2.86`
- **Origem alterada (mesmas versões exatas)**:
  - `torch`: `2.15.0` (PyPI) → `2.15.0+cpu` (`https://download.pytorch.org/whl/cpu`, 199,8 MiB)
  - `torchvision`: `0.29.2` (PyPI) → `0.29.2+cpu` (`https://download.pytorch.org/whl/cpu`, 1,6 MiB)
- **Outras dependências**: **0** versões alteradas, **0** pacotes adicionados.

## Tamanho das imagens antes e depois

| Imagem (`:t033-local-test`) | Antes (CUDA) | Depois (CPU) | Redução | Novo digest |
| --- | --- | --- | --- | --- |
| `ghcr.io/caiquesbrito/training-system/api` | 14,4 GB | **6,95 GB** | **-7,45 GB (-51,7%)** | `sha256:dbd8e5e73953f759cecac1da7f31a0fd3674b26397cc31e85a710531e3b51720` |
| `ghcr.io/caiquesbrito/training-system/worker` | 12,1 GB | **4,58 GB** | **-7,52 GB (-62,1%)** | `sha256:a330cf6ebca34391620752f87d981e40043d8b2d12bbdb732aa2f628795d02f5` |
| `ghcr.io/caiquesbrito/training-system/web` | 419 MB | 422 MB (Node 22.23.5) | +3 MB | `sha256:39e683e3cad952776e008d42e783cd8084bf27be40aac8faffe15b4f400ff844` |
| `ghcr.io/caiquesbrito/training-system/backup` | 431 MB | 451 MB (+`age`) | +20 MB | `sha256:c0739354c2e5238e723bcb2c2d80be8bbc512b500f422de5ea51e9df1d9c2981` |

Economia líquida nas imagens de aplicação (`api` + `worker`): **14,97 GB**. Carga offline do reranker na `api` (`--network none --read-only`) confirmada verde com PyTorch CPU em `evidencias/T-033/pytest-r2.txt`.
