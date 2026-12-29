## What Crux is

Crux is a set of courses where you build one real project each, one stage at a time. You write all the code yourself, in your own editor. After each stage you run its tests on your own computer. The tests check your program, and many of them compare it with a real tool that already exists, such as zlib, SQLite or nats-server. When a stage passes, the next one opens.

Nothing runs on a server. Your code, your progress, your hints and your notes stay on your computer.

## What you need

| You need | For | How to get it |
|---|---|---|
| Python 3.14 | every course | [python.org/downloads](https://www.python.org/downloads/). On Windows, tick "Add python.exe to PATH" |
| Git | downloading Crux | [git-scm.com](https://git-scm.com/downloads) |
| g++ | the message bus course only | On Windows, install [MSYS2](https://www.msys2.org), then run `pacman -S mingw-w64-ucrt-x86_64-gcc` in its terminal |
| An editor | writing your code | Any. VS Code works well |

You do not need a GPU for the energy course: it gives you real recorded readings.

The backtester course needs one Python package from stage 11 on. From the `crux` folder, run `python -m pip install -r courses/backtester/requirements.txt`.

To check, run `python --version` and `git --version` in a terminal. Python must say 3.14 or newer.

## Start one course

You only download the course you want. Open a terminal in the folder where you keep your projects, and paste these four lines. This example is for the gzip course:

```
git clone --filter=blob:none --sparse https://github.com/curiousvolt/crux
cd crux
git sparse-checkout set cli ui courses/compression
python cli/crux.py start compression
```

What each line does:

1. Downloads Crux without any course in it yet. It is small.
2. Moves into the new `crux` folder.
3. Picks the course you want: `cli` is the crux command, `ui` is the local site, and `courses/compression` is the course.
4. Makes your own code folder, `solutions/compression`, starts the local site and opens the course in your browser.

The course names are `compression`, `crash-db`, `msg-bus`, `llm-engine`, `agent-energy` and `backtester`. Each course page on the website shows the four lines with its own name already filled in.

To come back another day, open a terminal in the `crux` folder and run only the last line. It continues where you stopped.

## Add another course later

From the `crux` folder, start it by name:

```
python cli/crux.py start crash-db
```

If the course is not downloaded yet, this downloads it first. Each course has its own code folder and its own progress.

If you prefer to have every course at once, clone normally instead: `git clone https://github.com/curiousvolt/crux`.

## What is in the folder

```
crux/
  cli/                   the crux command and the local site's server
  ui/                    the local site's pages
  courses/compression/   one course
    course.json          its list of stages
    stages/              the lessons
    future.md            the future scope: ideas for after the last stage
    tests/               the tests that run against your code
    starter/             what your code folder starts with
    reference/           a full solution, shown only after many failed tries
    broken/              wrong solutions, used to check that the tests catch mistakes
  solutions/compression/ YOUR code: this is where you work
  data/progress.json     your progress
```

You only ever edit files in `solutions/`. Git ignores `solutions/` and `data/`, so updating Crux never touches your work.

## How a stage works

1. **Read the lesson.** Each one has the same parts: What you are building, The idea, Read first (links to the exact pages worth reading), Your task, How it is tested and Common mistakes.
2. **Write the code** in your code folder, in your own editor.
3. **Run the tests**, with the Run tests button on the stage page. The tests also run every earlier stage again, so you know at once if a change broke something that used to work.
4. **Read the result.** A failed test says what it ran, what it expected and what your program gave.
5. **Pass, and the next stage opens.**

A failed run counts as a **try** only if you changed your code since the last one. Running the same code twice, or a problem inside the tester itself, never counts. After 7 tries a hint opens. After 10 tries the solution for that stage opens.

### Decision stages

Some stages have no single right answer. Several designs pass, each one costs something else, and you choose. In these stages:

1. **Work out the floor** before you write code: the least that any design could cost. The lesson leads you there.
2. **Write down your prediction.** The first test run makes a file for you, `decisions/STAGE.md` in your code folder. Fill in Floor and Chosen, with a number in each. Until then nothing is run, and no try is counted.
3. **Run the tests.** They show what your design costs, next to the limits and the floor.
4. **Build a second design and measure it too.** One that misses a limit counts as well. Then fill in the rest of the file: what you rejected, why, and when you would change your mind.

Crux checks that the numbers in your file are ones you measured. It does not judge which design you picked.

Each stage ends with **Explain it back**: a few questions to answer in your own words, in the box beside the lesson. Your notes and answers are saved in your browser.

## Testing from a terminal

The button and the terminal do the same thing. From the `crux` folder:

| Command | What it does |
|---|---|
| `python cli/crux.py test` | Tests the stage you are on |
| `python cli/crux.py test --stage lz77` | Tests one stage, by the id shown in the lesson's address |
| `python cli/crux.py test --course crash-db` | Picks the course, when you have more than one |
| `python cli/crux.py status` | Shows every stage, passed or not, and your tries |
| `python cli/crux.py start compression` | Opens the local site again |

## When you finish a course

Each course has a **Future scope** page, at the bottom of the stage list on the left and on the course page. It lists ideas the tests do not cover, such as running on other hardware or comparing with more tools, and where you could try them for free. Each one is a good answer to "what would you do next?"

To show your project, put your code folder in its own repository and write a README with the numbers the tests printed, compared with the real tool. Say what it does and what it does not do. A short, exact claim is trusted more than a large one.

## Updating Crux

From the `crux` folder, run `git pull`. Your `solutions/` folder and your progress are not touched.

## Cruxie, your guide and coach

Cruxie is a small assistant inside the app. It uses your own model and your own key, so nothing goes through a Crux server (there is none). It is optional: Crux works fully without it.

**Set it up**

1. Start Crux and open the app. Go to **Settings**, then the **Cruxie & API** tab.
2. Choose a provider: Anthropic (Claude), OpenAI, Google Gemini, or an OpenAI-compatible address such as Ollama or LM Studio running on your computer.
3. Type the model name exactly as the provider calls it. For a local server, also give its base URL (for Ollama this is `http://localhost:11434/v1`). A key is optional for local servers.
4. Paste your API key and save. It is stored in `data/tutor.json` on your computer, is never shown in the page again, and is sent only to the provider you chose.
5. Open Cruxie from the pill at the bottom right of any screen, or press Ctrl+/ (⌘/ on a Mac).

**What it can see**

You choose, in the same tab: the lesson of the stage you are on, your latest test result, your code and your notes. The lesson and the test result are on by default. Your code and notes are off until you switch them on, and when they are on they are sent to your provider. The hint and the reference solution are added only after they unlock, at 7 and 10 tries, so Cruxie cannot give them away early.

**Two modes**

- **Guide** is for the library and the website. Tell it where you are and what you want, and it helps you pick a course or plan your week. It reads your progress and your goal.
- **Coach** starts by itself when you open a course or a stage. It reads the lesson and your test output, asks before it tells, and follows the hint ladder.

**Slash commands**

| Command | What it does |
|---|---|
| `/guide` and `/coach` | Switch mode. Coach needs a course open |
| `/goal text` | Set your goal, for example `/goal finish llm-engine by Jan 31`. `/goal` shows it, `/goal clear` removes it |
| `/next` | Ask what to do next, given where you are |
| `/hint` | Ask for a hint. It opens at 7 tries |
| `/review` | Explain back a stage that took many tries. `/review done` finishes it |
| `/sources` | Show what Cruxie can see right now |
| `/export` | Save the chat as a file |
| `/clear` | Clear the screen |

The website shows only a recorded demo of Cruxie. Chat itself works in the local app.

## If something goes wrong

| What you see | What to do |
|---|---|
| `python` is not found, or the version is below 3.14 | Install Python 3.14. On Windows, try `py -3.14` in place of `python` |
| `git sparse-checkout` is not a git command | Your Git is too old. Install a new one, or clone normally |
| g++ was not found | Install MSYS2 and its gcc, as in the table above. Crux also looks in `C:\msys64\ucrt64\bin` |
| Crux already seems to be running | It is open in another terminal. Use that one, or stop it with Ctrl+C |
| The tester has a fault | The problem is in the test, not your code, and it did not count as a try. Run it again |
| A speed stage fails only now and then | Speed tests compare with a real tool on your machine. Close heavy programs and run it again |
| The page says it cannot reach the Crux server | Start it again with `python cli/crux.py start` and the course name |
