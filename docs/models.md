[Guide](Guide.md) / Model implementation

# How RecallOS chooses questions and evaluates answers

RecallOS uses existing models and local rules. The project supplies book passages to a model when it needs an answer. Uploading a book creates a searchable index. There is no model training step in this workflow.

## Three ways to find the right text

| Reader’s action | How the server chooses evidence |
|---|---|
| Select a sentence | Use that selection. Attach a page reference when the text matches the supplied page after spacing is normalized. |
| Ask about a book without selecting text | Search the learner’s book, optionally within one chapter. Rank the matches and take up to six passages. |
| Start a Brain Test | Sample up to 12 pieces spread through the book or chapter. This gives later pages a chance to appear. A single test may cover only part of the material. |

### How search works

An **embedding** is a list of numbers representing text. The app compares the question’s list with each passage’s list. It also counts how many different words from the question appear in the passage.

The [ranking function](../apps/api/app/services/retrieval/retrieval.py) combines **70% vector similarity** with **30% query term coverage**. These weights rank passages. They have no role in grading the learner.

New books in live mode use [EmbeddingGemma 2](https://docs.sarvam.ai/api/token-factory/models/embeddinggemma-2). RecallOS sends passages in batches of up to 32 and uses the model’s search query prefix for questions. The server validates the order, size and length of each 768-value vector before saving it.

Existing 384-value indexes use the [local embedding code](../apps/api/app/services/retrieval/embeddings.py). It tries `intfloat/multilingual-e5-small` with the optional `embeddings` extra and otherwise hashes tokens and token pairs. Keep the same local model installed for older books. In mock mode, hosted passages are compared locally without rewriting saved vectors.

To upgrade one older book, open **Reading tutor → Upgrade book search** in live mode. Confirm only if you can share the book’s text with Sarvam. This can use credits. RecallOS replaces local vectors only after every batch succeeds. Page numbers, chunk IDs, notes and study history stay intact. A completed upgrade has no one-click undo. The library’s title and author filter still runs locally.

## How a question earns a source reference

```mermaid
flowchart TD
    A[Sample page text] --> B[Propose a question and quotation]
    B --> C{Valid prompt and expected ideas?}
    C -->|No| F[Discard candidate]
    C -->|Yes| D{Continuous quote found in a passage?}
    D -->|No| F
    D -->|Yes| E[Save prompt with the matched page]
```

The [live prompt](../apps/api/app/prompts.py) asks for a single quotation of 8–30 words. The [checker](../apps/api/app/services/learning/study.py) separately enforces 24–650 characters, at least five words, distinct prompts and a continuous match after text cleanup. It filters common advertising text. A proposed page number alone is insufficient.

The interface requests five questions. The actual count can be smaller. With zero matches, the API reports an error so the reader can try another chapter. The initial question response hides expected answers. A matched quote establishes where the words came from. A reader should still check whether the question and explanation make sense.

## How grading differs by mode

**Mock.** Local code can hide a distinctive word from a sentence. In the [sample lesson](demo.md), the exact missing word “evaporation” earns 100 and high confidence. For other answers the code estimates coverage using keywords and uses length as a rough measure of reasoning. A non-exact answer under eight words gets low confidence. A good paraphrase can score poorly, particularly across languages. The live grading weights below do not describe the mock calculation.

**Live.** The evaluator receives the question, excerpt, expected ideas, answer, page references and whether application matters. Its instructions ask it to accept paraphrases and multilingual answers, with the following emphasis.

| Criterion | Weight | Reader’s question |
|---|---:|---|
| Correctness | 40% | Did I explain the idea accurately? |
| Coverage | 30% | Did I include the important points? |
| Reasoning | 20% | Did I explain why? |
| Application | 10% | Could I use it in an example? |

The prompt asks for redistribution when application is irrelevant. The model supplies the total. Python checks the structure and score range rather than independently recomputing those four marks.

## What happens to the result?

The [learning engine](../apps/api/app/services/learning/engine.py) checks a structured response with Pydantic. It requires a finite score from 0 to 100, a confidence level and a recognized next action. Other fields include missing ideas, misconceptions and feedback. The live client can request one repair for invalid structured output.

A missing idea can lead to a targeted follow-up. That question inherits the original quotation and page. Its wording does not pass through the initial quotation checker again. The server uses the saved evidence and page for the answer when available. Low confidence and follow-up answers leave the calendar unchanged. [Review rules](memory.md) explain the next step.

[Provider requests](sarvam-integration.md) · [Privacy](privacy.md)
