# First test on a real project

The goal is a complete, clean copy of one of your projects that you could put on GitHub. Your original folder is only read. Nothing is uploaded.

Run every command from the installed `nexus-librarian` folder. Replace `/path/to/project` with the real folder and `/path/to/copy` with a folder that does not exist yet and is not inside the project.

## 1. Read the project

```sh
./librarian.sh onboard /path/to/project --workspace trial --mode single --confirm
```

```sh
./librarian.sh scan --wait --workspace trial
```

For a large folder, add `--exclude-prefix FOLDER` to `onboard` for downloads, old releases and build output. It makes the scan much faster.

## 2. See what the copy would hold

```sh
./librarian.sh copy-plan --workspace trial --project trial --destination /path/to/copy --organize --home-paths shorten
```

This writes nothing. It lists every file that is left out and why, every document that would move, and everything that blocks the copy.

| It says | What to do |
|---|---|
| `secret_content` | Open the line. Remove a real password from the project and change that password. For a false alarm add `--accept path/to/file` |
| `absolute_home_path` | Your user name is in the file. Fix code by hand, or add `--accept path/to/file` |
| `cannot_copy_symbolic_link` | Add `--exclude path/to/link` |
| `link_escaped` | A document links outside the project. Fix the link or add `--accept path/to/file` |
| Something you need is under "Left out" | Add `--include path/to/folder` |
| Something you do not want public is copied | Add `--exclude path/to/folder`, or a quoted pattern such as `--exclude '*.bak'` |

Files named in your `.gitignore` are left out for you. Repeat until it says Ready. `--exclude`, `--include` and `--accept` can be given many times.

## 3. Create the copy

Use the same options with `copy-apply`. The first run prints an approval code. The second run, with that code, creates the copy.

```sh
./librarian.sh copy-apply --workspace trial --project trial --destination /path/to/copy --organize --home-paths shorten
```

```sh
./librarian.sh copy-apply --workspace trial --project trial --destination /path/to/copy --organize --home-paths shorten --verify "your build or test command" --approve CODE
```

`--verify` runs your own command in a throwaway duplicate with your normal permissions. If it fails, nothing is created. Without it, nobody has checked that the copy builds. An approval works once, so repeat the first run after a failure.

## 4. Look before you publish

- Open the files listed as `not_readable_as_text`. Passwords or private details inside images, PDFs and databases cannot be detected.
- The secret check finds common formats. It does not find names, addresses, health details or an unusual password.
- The copy has no git history. That is deliberate, since old commits can hold deleted secrets.

## What to write down

For each run: did it find everything, was anything missing or wrongly blocked, did the copy build, and how long did it take. Ask it "where was I" with `./librarian.sh resume --project trial --workspace trial` and note whether the answer was right. It only knows handoffs and lines you saved with `remember`.
