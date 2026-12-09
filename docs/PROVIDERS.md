# Provider dan referensi API resmi

Adapter dibangun berdasarkan dokumentasi resmi berikut. Endpoint dan format response diverifikasi pada saat implementasi; katalog model selalu diambil langsung dari provider.

| Provider | Chat endpoint | Model catalog | Dokumentasi |
|---|---|---|---|
| Groq | `POST https://api.groq.com/openai/v1/chat/completions` | `GET https://api.groq.com/openai/v1/models` | https://console.groq.com/docs/api-reference |
| OpenRouter | `POST https://openrouter.ai/api/v1/chat/completions` | `GET https://openrouter.ai/api/v1/models` | https://openrouter.ai/docs/api/api-reference/chat/send-chat-completion-request |
| xKiro | `POST https://api.xkiro.com/v1/chat/completions` | `GET https://api.xkiro.com/v1/models` | https://docs.xkiro.com/api/chat-completions/ |
| Google Gemini | `POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent` | `GET https://generativelanguage.googleapis.com/v1beta/models` | https://ai.google.dev/api/generate-content |
| NVIDIA NIM | `POST https://integrate.api.nvidia.com/v1/chat/completions` | Katalog melalui konfigurasi/provider NVIDIA | https://docs.api.nvidia.com/nim/reference/llm-apis |
| Cohere | `POST https://api.cohere.com/v2/chat` | `GET https://api.cohere.com/v1/models` | https://docs.cohere.com/reference/chat |
| Tavily | `POST https://api.tavily.com/search`, `/extract`, `/crawl`, `/research` | N/A | https://docs.tavily.com/documentation/api-reference/introduction |

## Routing

Kapabilitas: `general`, `reasoning`, `coding`, `vision`, `review`, `rerank`.

Setiap route memiliki provider/model utama dan fallback berantai. Reviewer mencoba mengecualikan provider penulis kode agar review independen benar-benar menggunakan model berbeda bila fallback dikonfigurasi.

## Usage

Usage token diambil dari response resmi. Biaya hanya dicatat bila provider mengembalikan nilai biaya. AOGI tidak menebak harga model.

## Tavily

- Search: discovery sumber.
- Extract: konten dokumentasi prioritas.
- Crawl: traversal situs dokumentasi.
- Research: laporan multi-sumber dengan polling `request_id`.

Tavily yang belum dikonfigurasi menghasilkan status `skipped/unconfigured`, bukan sumber palsu.
