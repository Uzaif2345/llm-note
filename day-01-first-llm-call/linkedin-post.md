Day 1 of building in public: my first LLM call from the terminal — no chat box, no framework.

I know Python. What I didn't really understand: how APIs, AI agents and data storage fit together. So I'm doing one small project a day and shipping it in the open — code on GitHub, notes here.

Today's build: llm-note.

It takes a question from the terminal, sends it to a free LLM API, prints the answer and saves it as a Markdown note.

What it taught me:

- An API key is just a password for a service — it belongs in a .env file, never in code
- A chat request is one HTTP POST: JSON in, JSON out
- The OpenAI-compatible /chat/completions format is the same across many providers
- A tiny --demo mode means anyone can run the project with no key at all

The whole thing is Python standard library: no pip installs, no frameworks.

Next up, day 2: making the model return structured data instead of paragraphs.

#BuildInPublic #Python #LLM #APIs #LearningInPublic
