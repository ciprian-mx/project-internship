# Assistants

The app does its own searching, reading and scoring without any AI. An assistant adds drafts: the letter, answers to a form's questions, advice for your CV, a second opinion on a posting, questions for an interview. There are three ways to use one. You can change at any time, and requests that wait stay where they are.

## 1. The app asks a model by itself

Open Settings, Assistant, choose one and press Connect. The app asks it one short question and saves the connection only when the answer comes.

![Settings, Assistant: the models that can be connected](images/assistant.png)

**With a plan you already have.** The app uses the maker's own program on your computer, so there is no key and no extra bill. Install it and sign in once in a terminal:

| Plan | Program | Sign in with |
| --- | --- | --- |
| ChatGPT | [Codex](https://developers.openai.com/codex/cli) | `codex login` |
| Google account | [Antigravity](https://antigravity.google/docs/cli/install) | `agy` |
| Claude | [Claude Code](https://code.claude.com/docs/en/setup) | `claude` |

The desktop programs of the same makers are something else: the app needs the command line version.

**With a key.** Create it on the maker's page and paste it: [OpenAI](https://platform.openai.com/api-keys), [Google Gemini](https://aistudio.google.com/apikey), [Anthropic](https://platform.claude.com/settings/keys) or [OpenRouter](https://openrouter.ai/settings/keys). "Another service" takes any address that understands the OpenAI API, for example Mistral, Groq, DeepSeek or a server of your university. The key stays in `private/keys.json` on your computer. On Windows it is encrypted for your user account. It is never part of a backup.

**With a model on your computer.** Install [Ollama](https://ollama.com/download) or [LM Studio](https://lmstudio.ai/download) and load a model there. Nothing leaves the computer, but letters are weaker than from a large model.

## 2. You copy and paste

Press "Ask the assistant" on an application and then "Copy the question". It holds the posting, your CV, your letter so far and the rules. Paste it into any chat, copy the whole answer and paste it back. The app puts the letter, the answers and the notes where they belong.

## 3. An assistant works in this folder

Codex, Antigravity, Claude Code and Cursor can open the folder of the app. They read [AGENTS.md](../AGENTS.md), which explains the commands and the rules. Write "do my requests". In the Claude desktop app, open a chat, choose "Add folder" in the + menu and pick this folder. This is the only way for two kinds of requests that need a browser: filling in a form together with you, and reading postings on sites that refuse programs.

An assistant in the folder sees everything in `private/`, your name included. The other two ways send only what a request needs.

## What to leave to it and what to do yourself

| Assistant | You |
| --- | --- |
| Find out whether you can apply | Decide whether you want to |
| Draft the letter and the answers | Fill the yellow gaps, change what does not sound like you |
| Suggest changes to the CV | Check that every line is true |
| Fill in the form with you, if you ask | Sign in, attach files, read everything, press Submit |

## Every day by itself

While the app is open it searches once a day. For a computer that is on but where the app is closed, let the system run this command in the folder of the app, with the Task Scheduler on Windows or cron on macOS and Linux:

```
python -m app routine
```

It searches, lets the connected model do what is waiting, saves a backup and prints what is new and due.

If your assistant has scheduled tasks and can open this folder, this text is a good start:

> Every evening, work in my internship folder and follow its AGENTS.md. Do the open requests (python3 -m app requests). If there was no search today, run python3 -m app search --minutes 2. Then tell me in a few lines what is due in the next seven days and which new postings fit best (python3 -m app matches). Do not send, submit or delete anything.

Your computer has to be on and online at that time, because the folder is on it. If you also connect your mail, the assistant can look for answers from companies and update the stages. Ask it to only read.
