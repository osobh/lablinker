---
name: lab-graph
description: Explore the lab's knowledge graph: experiments, sites, cell lines, treatments, conditions, files and derived datasets, and how they connect. Use for questions about what is linked to what.
---

# Lab graph

## Commands

- `python3 scripts/lablinker.py graph`: all nodes and links.
- `python3 scripts/lablinker.py tool graph_neighbors node=<node id>`: everything linked to one node, for example `exp:EXP-A-1120`.
- `python3 scripts/lablinker.py ontology`: the vocabulary and rules links must follow.

## Rules

- Distinguish approved links from proposed ones; a proposed link is not yet fact.
- Describe paths in plain words, for example "this image belongs to the treated condition of Site B's 3 December run".
