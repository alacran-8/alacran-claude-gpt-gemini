# Contributing

Thanks for helping. Translations, bug reports and test results from other systems are all welcome.

## Before you start

1. Pick an [open issue](https://github.com/alacran-8/alacran-claude-gpt-gemini/issues), or open one for your idea.
2. Comment on the issue to say you are taking it, so two people do not do the same work.
3. Fork the repository, create a branch from `master`, and open a pull request to `master`. Keep one topic per pull request.

## Translating the README

1. Copy `README.md` to `README.<code>.md`, for example `README.de.md`.
2. Translate the text. Do not change commands, options, code blocks, file names or link targets. If you translate headings, update the links in the page that point to them.
3. Keep the images that end in `-en.svg` and translate their alt text. You do not need to translate the images.
4. Add your language to the language line at the top of every README file.
5. Keep the claims and numbers exactly as they are in the English version.

You may use AI tools, but read the whole text yourself before you send it. You should be fluent in the language.

`ork` supports English and Turkish output (`ORK_LANG=en` or `ORK_LANG=tr`). Adding other CLI languages is not part of a README translation.

## Changing code

You need Python 3.11 or newer and Git. Run the tests before you open a pull request:

```text
python -m unittest discover -v
```

The tests use fake model commands and spend no quota. Add a test when you change behavior. The design is in [SPEC.md](SPEC.md).

## Reporting a bug

Include your operating system, the Python version, the command you ran and the full error. Remove personal paths, tokens and account details first.

## License

Contributions are released under the [MIT License](LICENSE).
