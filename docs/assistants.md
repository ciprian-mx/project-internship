# Assistants

The app does its own searching, reading and scoring without any AI. An assistant writes: the letter, a CV for this posting, answers to a form's questions, a second opinion, messages to people, questions for an interview and feedback on your answers, a project that closes your skill gaps. And it does what you say in the chat. There are three ways to use one. You can change at any time, and requests that wait stay where they are.

## 1. The app asks a model by itself

Open Settings, Assistant, choose one and press Connect. If you are not signed in to it yet, the maker's own sign-in page opens first. The app asks it one short question and saves the connection only when the answer comes.

![Settings, Assistant: the models that can be connected](images/assistant.png)

**With a plan you already have.** The app uses the maker's own program on your computer, so there is no key and no extra bill. Install it and press Connect. If the button cannot sign you in, do it once in a terminal:

| Plan | Program | Sign in with |
| --- | --- | --- |
| ChatGPT | [Codex](https://developers.openai.com/codex/cli) | `codex login` |
| Google account | [Antigravity](https://antigravity.google/docs/cli/install) | `agy login` |
| Claude | [Claude Code](https://code.claude.com/docs/en/setup) | `claude auth login` |

The desktop programs of the same makers are something else: the app needs the command line version.

**With a key.** Create it on the maker's page and paste it: [OpenAI](https://platform.openai.com/api-keys), [Google Gemini](https://aistudio.google.com/apikey), [Anthropic](https://platform.claude.com/settings/keys) or [OpenRouter](https://openrouter.ai/settings/keys). "Another service" takes any address that understands the OpenAI API, for example Mistral, Groq, DeepSeek or a server of your university. The key stays in `private/keys.json` on your computer. On Windows it is encrypted for your user account. It is never part of a backup.

**With a model on your computer.** Install [Ollama](https://ollama.com/download) or [LM Studio](https://lmstudio.ai/download) and load a model there. Nothing leaves the computer, but letters are weaker than from a large model.

### Leave it to your assistant

"Leave it to Claude", or whatever yours is called, stands on every application. The app then reads the posting and the form, asks the model for the letter, the answers and, if you want, a CV for this posting, checks what comes back and makes the PDF files. You see each step while it happens and can stop it. "Ask for something else" is for a single part, or for a wish such as "mention my robotics project". People, Practice and Skill gaps have buttons of their own for what an assistant can do there.

Under Settings, Assistant, you choose what goes without asking:

- **Prepare what I save.** Every posting that you save gets its letter, CV and answers right away.
- **Adapt my CV to every posting.** It picks and reorders what is in your CV and adds nothing. Otherwise it takes the version that fits best.
- **New postings that it picks and prepares each day.** After the daily search it takes the best ones that are clearly open to you.

![Settings, Assistant: what it does by itself](images/by-itself.png)

The app has to be open for this. When your plan reaches its limit, everything waits and goes on by itself later. When a job site does not answer, the app tries it again every half hour, four times at most.

### Tell the agent what to do

"Tell the agent" is at the top of every page, and Ctrl+I opens it too. It works with your postings, applications, to-do list, people and settings:

| You say | What happens |
| --- | --- |
| Remove everything that has no details, only a name | The postings are set aside, the applications go to the trash |
| Remove the 20 postings that fit me least | It picks them by their score |
| Prepare what was posted in the past week | It saves these postings, and your assistant prepares one after the other, the best fit first |
| Never show me anything from Acme again | Its postings are gone, and the search skips the company |
| I sent the one for Quay Robotics yesterday | The stage changes, and in two weeks you get a reminder to ask |
| Which ones close in the next two weeks? | You see them in the chat, with links |
| Look for new postings and prepare the three best | It starts the search, waits for its end and goes on |
| I got this email: ... | It finds the application and changes the stage, the dates and the history |
| The text of a posting | It says whether you can apply and how well it fits you |
| Undo that | It is as it was before |

![The agent next to the Find page](images/agent.png)

**You can undo everything.** Under each answer you see what has changed, with the names and "Undo". That takes back this one change, also later, and leaves alone what you have changed yourself since then. The app remembers the last 200 changes.

**Good to know.** After one sentence it prepares 20 applications at most, unless you say a number, because each one takes a minute or two of your plan. It leaves out what is closed to you and what the app could not read yet, and says how many that are. A question gets an answer and changes nothing.

**What it cannot do.** The model only names the steps, and the app does them. There is no step for sending, signing up or deleting for good, and the app opens only links that you wrote in the chat yourself. So a posting that tries to give orders to an AI does not get far.

**What the model gets to see.** Your messages, your to-do list, and what is in your postings and applications as far as it needs that, also your notes and letters. Your name, address, phone number, email, birthday and links are taken out first. The conversation is on your computer, in `private/chat.json`.

**Without a connection** you still have the ready-made orders: remove everything without details, show the best new postings, and what is due.

### What is left for you

When it is done, the page of the application says "Ready to send" or lists what only you can do:

- a gap in the letter, because your documents do not say it
- a number or a name that is in none of your documents: correct it, or press "It is right"
- a question of the form that speaks to an AI, or that nobody but you can answer

Some companies ask for applications that are written without AI. The app shows the sentence and leaves those to you.

## 2. You copy and paste

Without a connection, press "Leave it to an assistant" or "Ask for something else" on an application and then "Copy the question". It holds the posting, your CV, your letter so far and the rules. Paste it into any chat, copy the whole answer and paste it back. The app puts the letter, the answers and the notes where they belong and makes the PDF.

## 3. An assistant works in this folder

Codex, Antigravity, Claude Code and Cursor can open the folder of the app. They read [AGENTS.md](../AGENTS.md), which explains the commands and the rules. Write "do my requests". In the Claude desktop app, open a chat, choose "Add folder" in the + menu and pick this folder. Two kinds of requests need this way, because they need a browser: filling in a form together with you, and reading postings on sites that refuse programs. It is also the way to have your mail read (see [below](#your-mail)). If Codex, Antigravity or Claude Code is on your computer, "Do it with" opens it in this folder with the task.

It can do nearly everything that the agent in the chat can, with `python -m app do`. What it changes that way stands in the chat of the app, with an "Undo".

An assistant in the folder sees everything in `private/`, your name included. The other two ways send only what a request needs.

## What to leave to it and what to do yourself

| Assistant | You |
| --- | --- |
| Find out whether you can apply | Decide whether you want to |
| Write the letter and the answers | Fill the yellow gaps, change what does not sound like you |
| Adapt the CV to the posting | Check that every line is true |
| Fill in the form with you, if you ask | Sign in, read everything, press Submit |

## Every day by itself

While the app is open it searches once a day. For a computer that is on but where the app is closed, let the system run this command in the folder of the app, with the Task Scheduler on Windows or cron on macOS and Linux:

```
python -m app routine
```

It searches, picks and prepares as many new postings as you have set, lets the connected model do what is waiting, saves a backup and prints what is new and due.

If your assistant has scheduled tasks and can open this folder, this text is a good start:

> Every evening, work in my internship folder and follow its AGENTS.md. Run python3 -m app routine --minutes 2, then do the open requests (python3 -m app requests). Then tell me in a few lines what is ready to send, what is due in the next seven days and which new postings fit best (python3 -m app matches). Do not send, submit or delete anything.

Your computer has to be on and online at that time, because the folder is on it.

### Your mail

The app never connects to a mailbox. There are three ways to keep it up to date:

- **Paste.** Copy an email from any inbox and paste it under Applications, "Paste an email", or into the chat with the agent. The app finds the application, the stage and the date.
- **Let your assistant read.** If its program can connect to your mail, add this to the text above: "Read my mail for answers from companies since the last time and note them with python3 -m app mail. Only read: do not answer, move or delete anything."
- **One inbox for all.** If you applied with a second address, such as the one from your university, let that inbox forward to the one that your assistant reads. This covers only new emails, so forward older ones by hand. Some universities do not allow a rule for this. Then the app reminds you every two days to look there yourself.

Tell the app which addresses you use, and who reads each one, on the same page.
