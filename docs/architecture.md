# How it works

```
Browser -> Caddy -> gateway -> auth     -> PostgreSQL (schema auth)
                            -> chat     -> PostgreSQL (schema chat)
                            -> billing  -> PostgreSQL (schema billing), Razorpay
                            -> agent    -> AI providers, Qdrant, files
           gateway and agent -> Redis
```

- **Gateway** is the only public service. It holds the session cookie, applies rate limits and size limits, removes any
  identity headers a client sends, adds trusted ones and forwards bytes without buffering.
- **Auth** checks Google sign-ins and owns credits. A debit is one conditional update, so a balance cannot go below zero.
- **Chat** stores conversations and messages. Every query includes the owner.
- **Billing** creates Razorpay orders and grants credits once per order, however often the payment is reported.
- **Agent** runs one turn: choose a specialist, check quotas, reserve credits, stream the answer, save, settle.

## One turn

1. Checks that can fail with a normal HTTP error: size, file type, ownership of the chat.
2. An attached file needs enough credits for the answer. It is stored, and a PDF is indexed.
3. `meta` announces the specialist and price, then quotas are checked and credits reserved.
4. The specialist streams `status`, `sources`, `artifact`, `attachment` and `token` events.
5. The message pair is saved, the charge is committed, and `done` is sent.

| How it ends | Charge |
|---|---|
| Finished | Kept |
| Any error, including a failed save | Refunded |
| Stopped after some text arrived | Kept, and the text is saved |
| Stopped before any text | Refunded |

## What each provider receives

| Provider | Data |
|---|---|
| Google AI (or Groq, OpenRouter) | Prompts, recent messages, PDF excerpts, attached images |
| Google embeddings | Text of uploaded PDFs and questions about them |
| Tavily | The search question |
| Pollinations | The rewritten image description |
| Razorpay | Name and email at checkout, internal account ID |

Free AI plans may use submitted data to improve products. Check each provider's terms before uploading private documents.
