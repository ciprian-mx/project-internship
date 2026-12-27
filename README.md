# Internship CRM

A small app that finds internships, checks whether you can really apply, and prepares the whole application: the letter as a PDF, the right CV and an answer to every question of the form. You read it, change what you like and send it.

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

**Finds internships.** A search reads public lists on GitHub, the monthly "Who is hiring?" thread on Hacker News, job portals that allow it, and the careers pages of more than 500 companies. The first one takes about five minutes, and postings show up while it runs. After that it runs by itself once a day while the app is open. The lists are strongest in tech. For other fields, follow the companies you like and use "Other job sites", which opens LinkedIn, Indeed, EURES and the sites of your countries with your words filled in.

**Reads each posting for you.** It opens the best ones and compares them with your studies, graduation date, free months, languages and right to work. "PhD students only", "6 months" or "no visa sponsorship" then cost you no time. You always see the reason and the sentence it comes from, and you can overrule it.

**Scores how well it fits you, from 0 to 100.** The number has four parts, and the app shows each one: the kind of work (30), your skills against what the posting asks for (30), whether you can apply (25) and the place (15). You also see which skills you have and which are missing.

![The Find page: postings sorted by fit, with the parts of the score](docs/images/find.png)

**Prepares the application when you save a posting.** With an [assistant](#connect-an-assistant) connected, it does this by itself, one application after the other:

1. It reads the posting and the questions of the form.
2. It answers what your profile already says, such as when you can start.
3. It chooses the CV that fits best, or adapts it to the posting if you want that.
4. It writes the letter and makes the PDF.
5. It drafts the answers to the open questions.

The page of the application then says "Ready to send", or lists what only you can do: a gap in the letter, a number that is in none of your documents, a question about yourself. Without an assistant the app still does steps 1 and 2 and chooses the CV when that is clear.

![One application, ready to send: the letter as a PDF, the CV and the answers](docs/images/application.png)

**Fills in the form.** A bookmark puts your details and answers into the open form and attaches the PDF files. It leaves consent boxes and personal questions, such as gender, to you. For forms where that does not work there is a sheet to copy from, which can stay on top of other windows (Chrome and Edge).

It never sends an application and never signs you in anywhere. You read everything and press Submit yourself.

## Choose what it looks for

Everything is under Settings, and "Change" on the Find page opens the same choices.

![Settings: fields of work, each with how much you want it](docs/images/settings.png)

You can set:

- 22 fields of work, each as "Maybe", "Good" or "First choice", and your own words such as "robotics"
- countries, regions such as the EU or the Nordics, single cities, and remote
- internships, working student jobs, a thesis with a company, co-ops, placement years, apprenticeships and first jobs
- the time of the year, the year, paid only, companies and words to leave out
- which lists the search reads, and companies that you follow: paste the link to a careers page, and every search reads all of its postings

## Connect an assistant

The app works without any AI. With an assistant it writes letters, adapts your CV, answers the questions of a form and gives a second opinion on a posting. Choose one of these under Settings, Assistant:

| What you have | How it works |
| --- | --- |
| A ChatGPT, Google or Claude plan | The app asks through the maker's own program on your computer: Codex, Antigravity or Claude Code. No key needed. |
| An API key | OpenAI, Google Gemini, Anthropic, OpenRouter, or any service with an OpenAI-compatible address. The maker bills what you use. |
| A strong computer | Ollama or LM Studio. Free, and nothing leaves the computer. |
| Any chat | "Copy the question" gives you the complete text for ChatGPT, Gemini, Claude or another chat. Paste the answer back and the app puts it in its place. |
| An assistant that works in folders | Open this folder in Codex, Antigravity, Claude Code or Cursor and write "do my requests". It follows [AGENTS.md](AGENTS.md). |

Then press "Leave it to ChatGPT", or whatever yours is called, on any application. In the same place you choose how much goes by itself: prepare every posting that you save, adapt the CV to each one, and pick a few new postings every day and prepare them.

Before a question goes to a model, the app takes out your name, address, phone number, email, birthday and links. "See what it is asked" shows the exact text. When a draft has a number or a name that is in none of your documents, the app asks you to check it. [More about assistants](docs/assistants.md)

## When a posting stays "Not read yet"

The app opens postings by itself while it is open. Each site has its own queue, because some allow only a few requests at a time. When a site asks for a pause, the app waits and tries again later.

Some sites refuse programs. Workday, which many large employers use, often does so after a few postings. The app does not try to get around that. There are two other ways to the same check and the same score: open the posting, copy its text and paste it into the app, or let an assistant that has a browser on your computer read them.

## Your data

Everything personal is in the folder `private/`: your profile, letters, CVs, applications and the internships it found. These things keep it out of a public repository:

- `.gitignore` ignores everything except the named parts of this project, and on top of that every document, spreadsheet, mail, key and database file.
- A check before each commit compares the files with your own details: name, email, phone, links, model keys and passages from your letters. The app switches it on at its first start.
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
python -m app routine         search, let the connected model work, save a backup: for a daily task
python -m app --help          all commands
```

## Make it better for everyone

- **Add a company.** Paste its careers page under Settings, Companies and sources, to see whether the app can read it. To share it with everyone, add it to `config/companies.json`: for `jobs.ashbyhq.com/acme` that is `"acme": "Acme"` under `ashby`.
- **Add a job site** that students in your country or field use to `config/sites.json`.
- **Fix a wrong decision.** The rules that read postings are in `app/fit.py`. Add the sentence that it misread to `tests/test_fit.py` first, then change the rule.
- **Teach it a field or a skill.** Fields of work are in `app/fields.py`, skills in `app/score.py`, each with a test next to it in `tests/`.
- Run `python -m unittest` before you open a pull request. The app uses only Python's standard library and plain JavaScript, so there is nothing to build.

The code is under the [Apache License 2.0](LICENSE). The fonts Archivo and STIX Two are under the SIL Open Font License, which is next to them in `app/web/fonts`.
