# Grok Bot Hackathon: Massachusetts Infrastructure

AI agents that work for the public owners of Massachusetts **K-12 school buildings** and **bridges**. They read inspection reports, rank capital projects, draft paperwork, and keep projects from stalling.

Stack: Python, the [Grok API](https://docs.x.ai) (OpenAI-compatible), Streamlit for the demo.

## Setup

You need Python 3.11 or newer (`python3 --version`).

```bash
git clone https://github.com/charleslrt20/grok_hackathon.git && cd grok_hackathon

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # then paste your XAI_API_KEY into .env
```

Calling Grok from Python:

```python
import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(api_key=os.environ["XAI_API_KEY"], base_url="https://api.x.ai/v1")
reply = client.chat.completions.create(
    model=os.environ.get("GROK_MODEL", "grok-4.6"),
    messages=[{"role": "user", "content": "Hello"}],
)
print(reply.choices[0].message.content)
```

If you add a package, add it to `requirements.txt` in the same commit so everyone else can `pip install -r requirements.txt`.

## Data

Put the hackathon datasets in `data/`. The folder is **gitignored**, so share files through the event channel or a drive, not git. See [data/README.md](data/README.md).

## Working together

1. Pull first: `git checkout main && git pull`
2. Branch: `git checkout -b <your-name>/<feature>` (for example `alex/pdf-ranking`)
3. Commit small and often.
4. Push and open a PR into `main`. Ask a teammate to look, then merge. Keep PRs small so review takes minutes.
5. After a merge, everyone runs `git pull` on `main` and updates their branch.

**Never commit `.env` or the datasets.** `.gitignore` already covers both. Check `git status` before committing.

## Hackathon tracks

- **K-12 schools:** cities and towns renovating and rebuilding aging school buildings (Boston alone has committed $2B through its Green New Deal for BPS).
- **Bridges:** the Commonwealth's backlog of bridge repairs and replacements.

Each track comes with a real owner and a dataset on the day.
