# Internship CRM

A small app that finds internships, checks whether you can really apply, and prepares the whole application: the letter as a PDF, the right CV and an answer to every question of the form. You read it, change what you like and send it. Then it helps you get ready for the test and the interview. You can also simply tell it what to do.

It is made for students in any field, from software to architecture to law. It runs on your own computer. There is no account and no server, and nothing to install besides Python. Your data stays in one folder that Git never publishes.

![The Today page: what to do next, the week, and new postings](docs/images/today.png)

## Start

1. Install [Python](https://www.python.org/downloads/) 3.8 or newer. On Windows, tick "Add python.exe to PATH". Anaconda works too.
2. Download this repository (Code, then Download ZIP) and unpack it, or clone it.
3. On Windows, double-click `start.bat`. If Windows warns you about the file, choose "More info", then "Run anyway".
   On macOS and Linux, open a terminal, type `sh` and a space, drag `start.sh` into the window and press Enter.

The app opens in your browser. The first time it asks for your CV, reads it on your computer and fills in what it finds: name, contact details, studies, languages and skills. You check that, say what you are looking for, and the first search starts. This takes about three minutes. Without a CV you fill in the pages by hand.

![The first start: studies and skills, filled in from a CV](docs/images/setup.png)

To look around first, run `python -m app --demo`. It opens the app with made-up data.

## What it does

### Finds internships that you can get

**Searches.** It reads public lists on GitHub, the monthly "Who is hiring?" thread on Hacker News, job portals that allow it, and the careers pages of about 600 companies. Some countries have more: Romania has two job sites of its own and companies that hire mostly there, Germany has Arbeitnow and Sweden its public employment service. The first search takes about five minutes, and postings show up while it runs. After that it runs by itself once a day while the app is open. The lists are strongest in tech. For other fields, follow the companies you like and use "Other job sites", which opens LinkedIn, Indeed, EURES and the sites of your countries with your words filled in.

**Reads each posting for you.** It opens the best ones from every place on your list and compares them with your studies, graduation date, free months, languages and right to work. "PhD students only", "6 months" or "no visa sponsorship" then cost you no time. You always see the reason and the sentence it comes from, and you can overrule it.

**Scores how well it fits you, from 0 to 100.** The number has four parts, and the app shows each one: the kind of work (30), your skills against what the posting asks for (30), whether you can apply (25) and the place (15). You also see which skills you have and which are missing.

![The Find page: postings sorted by fit, with the parts of the score](docs/images/find.png)

### Does what you tell it

"Tell the agent" is at the top of every page, and Ctrl+I opens it too. Say in your own words and your own language what you want done, and it does it:

- "Remove all postings that have no details, only the name."
- "Prepare the internships that were posted in the past week."
- "Never show me anything from Acme again."
- "I sent the one for Quay Robotics yesterday."
- "Which of the new ones in Germany can I do without German?"

You can also paste an email from a company, or the text of a posting that the app could not open. It goes where it belongs.

![The agent next to the Find page: two orders, what each one changed, and a way to undo it](docs/images/agent.png)

It does not ask for permission first, because you can undo everything: under each answer you see what has changed, with the names. A question gets an answer and changes nothing. It never sends anything, and what it removes goes to "Set aside" or to the trash.

The agent understands you through a connected [assistant](#connect-an-assistant). Without one you still have the ready-made orders for removing and looking.

### Prepares the whole application

With an [assistant](#connect-an-assistant) connected, it prepares every posting that you save, one after the other:

1. It reads the posting and the questions of the form.
2. It answers what your profile already says, such as when you can start.
3. It chooses the CV that fits best, or adapts it to the posting if you want that.
4. It writes the letter and makes the PDF.
5. It drafts the answers to the open questions.

The page of the application then says "Ready to send", or lists what only you can do: a gap in the letter, a number that is in none of your documents, a question about yourself. Without an assistant the app still does steps 1 and 2 and chooses the CV when that is clear.

![One application, ready to send: the letter as a PDF, the CV and the answers](docs/images/application.png)

### Helps you send it

**A sending session.** Set a timer, 15 minutes unless you change it in the settings, and go through everything that is ready, the best fit first. Each application has four steps, and each step has its button:

1. Open the form.
2. Drag your files into it. "Open the folder" shows your CV and your letter. You can leave the folder open, because it always has the files of the application in front of you.
3. Copy your answers. Press a line in the list, then paste it into the form.
4. Read it over, send it there and press "Mark as sent". The next one comes.

![A sending session: the four steps, the list to copy from, and the timer](docs/images/session.png)

In Chrome and Edge a small window with all of this stays on top of the form, so you do not have to go back and forth:

<img src="docs/images/session-small.png" width="300" alt="The small window on top of the form: the timer, the folder, the answers to copy, and Mark as sent">

The app also shows what needs only a little to be ready, and old postings that you can let go. The folder and the list are on the page of every application too, under "Form".

**Fills in the form.** A bookmark can do steps 2 and 3 for you: it puts your details and answers into the open form and attaches the PDF files. It leaves consent boxes and personal questions, such as gender, to you.

It never sends an application or a message, and never signs you in anywhere. You read everything and press Submit yourself.

### Stays with you after that

**Emails from companies.** Paste an email or drop its file, whichever inbox it came to. The app finds the application, says whether it is a confirmation, an invitation or a rejection, and shows the sentence that says so. When you save, the stage, the dates and the history change. If companies also write to a second address, such as the one from your university, the app reminds you to look there. It never asks for the password of a mailbox.

**Practice for tests and interviews.** An invitation gets a plan up to its date, and questions that come from the posting, your CV and your field. Answer out loud against the clock, record yourself, and note how it went. An assistant can add questions for this one team and say what would make your answers better.

![Practice: a plan up to the day of the test, and questions to answer out loud](docs/images/practice.png)

**People, not only forms.** Note whom you could write to: a recruiter, somebody in the team, a graduate of your university. The app opens the right searches, starts the message for you, and tells you when to write once more. It reads no profiles and sends nothing.

### Shows you how to get better

**What works for you.** Which applications got further? The app compares them by how soon you applied, CV, kind of work, place and more. It says how sure it is, because with few applications most differences are chance.

**Skill gaps.** It counts what the postings that suit you ask for and your CV does not show, and suggests one small project that covers several of these skills.

![What works for you: applications that got further, compared by how soon they were sent](docs/images/improve.png)

## Choose what it looks for

Everything is under Settings, and "Change" on the Find page opens the same choices.

![Settings: fields of work, each with how much you want it](docs/images/settings.png)

You can set:

- 22 fields of work, each as "Maybe", "Good" or "First choice", and your own words such as "robotics"
- countries, regions such as the EU or the Nordics, single cities, and remote
- internships, working student jobs, a thesis with a company, co-ops, placement years, apprenticeships and first jobs
- the time of the year, the year, paid only, companies and words to leave out
- which lists the search reads, and companies that you follow: paste the link to a careers page, and every search reads all of its postings
- how many applications you want to send each week, and how long a sending session takes

## Connect an assistant

The app works without any AI. With an assistant it does what you say in the chat, writes letters and messages, adapts your CV, answers the questions of a form, gives a second opinion on a posting and helps you practise. Choose one of these under Settings, Assistant:

| What you have | How it works |
| --- | --- |
| A ChatGPT, Google or Claude plan | The app asks through the maker's own program on your computer: Codex, Antigravity or Claude Code. No key needed. |
| An API key | OpenAI, Google Gemini, Anthropic, OpenRouter, or any service with an OpenAI-compatible address. The maker bills what you use. |
| A strong computer | Ollama or LM Studio. Free, and nothing leaves the computer. |
| Any chat | "Copy the question" gives you the complete text for ChatGPT, Gemini, Claude or another chat. Paste the answer back and the app puts it in its place. |
| An assistant that works in folders | Open this folder in Codex, Antigravity, Claude Code or Cursor and write "do my requests". It follows [AGENTS.md](AGENTS.md). |

Then press "Leave it to ChatGPT", or whatever yours is called, on any application. In the same place you choose how much goes by itself: prepare every posting that you save, adapt the CV to each one, and pick a few new postings every day and prepare them.

Before a question goes to a model, the app takes out your name, address, phone number, email, birthday and links. "See what it is asked" shows the exact text. A letter needs only the posting, your CV and your answers. The agent in the chat also gets to see your lists of postings and applications, your notes and your to-do list. When a draft has a number or a name that is in none of your documents, the app asks you to check it. [More about assistants](docs/assistants.md)

## When a posting stays "Not read yet"

The app opens postings by itself while it is open. Each site has its own queue, because some allow only a few requests at a time. When a site asks for a pause, the app waits and tries again later.

Some sites refuse programs. Workday, which many large employers use, often does so after a few postings. The app does not try to get around that. There are two other ways to the same check and the same score: open the posting, copy its text and paste it into the app, on its page or into the chat, or let an assistant that has a browser on your computer read them.

## Your data

Everything personal is in the folder `private/`: your profile, letters, CVs, applications, people, answers, the internships it found and your chat with the agent. These things keep it out of a public repository:

- `.gitignore` ignores everything except the named parts of this project, and on top of that every document, spreadsheet, mail, key and database file.
- A check before each commit compares the files with your own details: name, email addresses, phone, links, people you wrote to, model keys and passages from your letters. The app switches it on at its first start.
- `python -m app guard` shows what Git would publish right now.

Your email address is also part of every commit you make. Turn on "Keep my email addresses private" in GitHub under Settings, Emails, and use the address that GitHub shows there.

There is a small backup for each day in `private/backups`, and deleted things go to `private/trash`. To move to another computer, download a backup under Settings, Look and data, and choose "Restore a backup" on the first page there.

## Command line

```
python -m app                 open the app
python -m app search          look for new internships now
python -m app status          what is due and what is new
python -m app matches         new postings, the best fit first
python -m app show ID         everything about one application, and what is left to do
python -m app practice ID     the plan and the questions for an assessment or an interview
python -m app do              what the agent can do, as commands, for example:
                              python -m app do remove list=both details=false
python -m app mail FILE       what an email from a company says (--save notes it)
python -m app results         what works for you
python -m app skills          what good postings ask for and you do not show yet
python -m app routine         search, let the connected model work, save a backup: for a daily task
python -m app --help          all commands
```

## Make it better for everyone

- **Add a company.** Paste its careers page under Settings, Companies and sources, to see whether the app can read it. To share it with everyone, add it to `config/companies.json`: for `jobs.ashbyhq.com/acme` that is `"acme": "Acme"` under `ashby`. A company that hires mostly in one country goes under `local`, so that the app reads it only for people who look there.
- **Add a job site** that students in your country or field use to `config/sites.json`, and "Other job sites" opens it. If its rules and its terms allow programs, the app can also read it: see `app/sources.py`.
- **Fix a wrong decision.** The rules that read postings are in `app/fit.py`. Add the sentence that it misread to `tests/test_fit.py` first, then change the rule.
- **Teach it a field or a skill.** Fields of work are in `app/fields.py`, skills in `app/score.py`, each with a test next to it in `tests/`.
- **Add a question or a project.** Interview questions for your field are in `templates/questions.json`, projects that close skill gaps in `templates/projects.json`. No code needed.
- **Fix an email that it misread.** Add the sentence, with an invented company, to `tests/test_mail.py`, then change the rules in `app/mail.py`.
- Run `python -m unittest` before you open a pull request. The app uses only Python's standard library and plain JavaScript, so there is nothing to build.

The code is under the [Apache License 2.0](LICENSE). The fonts Archivo and STIX Two are under the SIL Open Font License, which is next to them in `app/web/fonts`.
