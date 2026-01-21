# llm-paste
Fetch context from python projecst to paste into an LLM.

AI generated code.

## Motivation
Working by pasting code into an LLM is pretty natural. But it runs into problems when your project gets big and it needn't need to be that big at all. This tool fetches *partial* context for sending to an LLM web chat.

This consists of a subset of the python used by some code and surrounding code

## Alternatives and prior work
Claude code and LLMs in general with MCP can read code on demand. This may be a better approach. But sometimes you just want to past some code


## Usage
Fetch all context related to a particular file.

```
llm-paste modules:file.py
llm-paste scripts
```

## About
I am @readwithai. I make tools for individual agency against the world.
I make lots of small tools like this. Follow me on github.
