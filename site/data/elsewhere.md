Tested on 3 December 2026 with the free Microsoft 365 Copilot Chat of a work account and with free ChatGPT: both built a working finder from this session's prompt (149 paragraphs for *best interests of the child*, as in the studio). The studio did some things for you; there, you do them yourself.

{{films}}

# Seven steps

1. **Data.** Download the file and keep it on your laptop. Do not attach it: in free ChatGPT the 8 MB file filled the whole conversation before the app was built. Show the chatbot two records instead; they are in the prompt below.
2. **Prompt.** Copy the prompt below, put your topic in, and paste it. It is this session's prompt with one block more, *The data*, and one change in *Limits*: the app opens gc.json itself, with a button.
3. **Plan.** The chatbot says what the data holds and lacks and writes a plan. It builds nothing yet, because the prompt says so.
4. **Change the plan, or approve it.** In your own words. Then: *I approve the plan. Build it now as one HTML file that I can download and open in my browser.*
5. **Build.** ChatGPT gives you a file to download. Copilot saves it in your OneDrive and gives a link: open it, then *Download*. OneDrive shows the page but does not run it.
6. **Test.** Open the downloaded file in your browser, choose gc.json, and do the three checks of *Test your app*.
7. **Improve.** One change in the same chat (*The citation should name the committee in full. Send the whole file again.*), then download the new file. Nobody sends an error back for you: say what you see.

{{file}}

```
GOAL AND WHY
When I write a submission on [my topic], I need the exact words of UN treaty bodies' General Comments, with a correct citation. A chatbot's paraphrase is not enough: I have to quote.

THE DATA
The file gc.json stays on my computer (8 MB, 7,304 paragraphs). This is how it begins; the real "records" list is much longer:
{"dataset": "gc", "title": "General Comments and General Recommendations of the UN treaty bodies, paragraph by paragraph", "count": 7304, "records": [
 {"id": "a-53-44-0001", "symbol": "A/53/44", "paragraph": 1, "committee": "CAT", "year": 1997, "title": "General Comment No. 01: Implementation of article 3 of the Convention in the context of article 22", "short_title": "GC1: Implementation of Art. 3  in the context of Art. 22", "doc_url": "https://docs.un.org/en/A/53/44", "text": "Article 3 is confined in its application to cases where there are substantial grounds for believing that the author would be in danger of being subjected to torture as defined in article 1 of the Convention.", "cited_articles": ["CAT art. 3", "CAT art. 1"], "footnotes": []},
 {"id": "a-53-44-0002", "symbol": "A/53/44", "paragraph": 2, "committee": "CAT", "year": 1997, "title": "General Comment No. 01: Implementation of article 3 of the Convention in the context of article 22", "short_title": "GC1: Implementation of Art. 3  in the context of Art. 22", "doc_url": "https://docs.un.org/en/A/53/44", "text": "The Committee is of the view that the phrase “another State” in article 3 refers to the State to which the individual concerned is being expelled, returned or extradited, as well as to any State to which the author may subsequently be expelled, returned or extradited.", "cited_articles": ["CAT art. 3"], "footnotes": []}
]}
In "text", [[fn:12]] marks where footnote 12 is cited; "footnotes" lists them as {"n": 12, "text": "..."}.

BEFORE YOU BUILD
Tell me what this data contains and what it lacks. Then write a plan. Do not build anything until I approve the plan.

LIMITS
The app opens gc.json from my computer with a button and uses nothing else. Never shorten or rewrite a paragraph. Nothing leaves my browser.

DONE LOOKS LIKE
I type a phrase and see every paragraph that contains it, word for word, each with its document symbol and paragraph number. I can copy a ready citation.

CHECK BEFORE YOU FINISH
Show how many paragraphs were searched. Say what the tool cannot do.
```

# What the studio did for you

- It gave the model the file's description and samples, and gave the app the file.
- It kept the rules for every app: one page, nothing sent out, quotations word for word.
- It sent an error back to the model by itself, and showed the app next to the chat.
- It kept every version, and the wall.

# What leaves your laptop

- **The file stays.** The app reads gc.json in your browser; the chatbot saw two records.
- **Copilot:** a file you attach is copied to your OneDrive, and the app it builds is saved there too. The chat stays in your work account.
- **ChatGPT:** a temporary chat is not kept in your history, but it may still use your memory and instructions. On a personal plan, check whether your chats train the model.
- Use the chatbot your organisation allows for the documents you work with.
