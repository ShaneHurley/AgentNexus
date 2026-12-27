# Human Documenter

[Open the example](example/index.html) · [Read the Markdown](example/guide.md) · [Edit the diagram](example/flow.mmd)

This example uses a short, edited Helium draft based on the dispatch fixture and myVoice v4.1.0. The HTML and SVG can be rebuilt with `node page.mjs example`. No private voice documents are bundled.

Run from this folder. The sibling Librarian supplies original evidence and the registered myVoice release.

    ./human-doc ../Librarian/examples/dispatch reserve_questions
    ./human-doc ../Librarian/examples/dispatch reserve_questions --writer helium
    python3.12 -B -m unittest discover -s tests

The first command runs offline and produces a factual draft, editable Mermaid source, a suggested comment, a myVoice writing prompt and a version lock. The second sends the selected evidence and voice guidance to the named model via Agent Nexus. It uses quota. Only run it on material you want the provider to see. The local run folder retains the prompt and model response. Check facts, failure paths, comments and voice before publishing. Neither command edits source files.

For Python, the guide flags branches, assignments with conditions, match guards and simple failures with their source lines. These notes cover a subset of the possible execution paths. Other file types get a cited excerpt and a source map. A live guide keeps the source-derived details after the prose. The writer rejects missing citations and repeated function declarations. Review the final text before sharing it.

The render function in components/human.py accepts a section, a dictionary with instructions and technical guidance, and the audience. It returns markdown, diagram, comment and prompt strings. The flowchart is a static reading of a Python section. Dynamic dispatch, side effects and arbitrary exception paths require human review.

For the HTML guide and SVG, install the pinned renderer with npm ci --ignore-scripts. Markdown and Mermaid work without Node. Rebuild a saved page with node page.mjs followed by the guide directory. The writer and renderer have separate tests.
