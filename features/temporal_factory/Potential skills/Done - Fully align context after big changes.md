Resulted skill: `align-docs-after-feature`
```
name: align-docs-after-feature  
description: Align all docs and context files (Obsidian vault notes under features/temporal_factory/, nested CLAUDE.md files, nested README.md files) with the real code after a big feature landed in the last N commits. Use whenever the user says they finished/completed/delivered a feature, refactor or big change over the last N commits and wants docs, context, PRDs, tasks, flow notes or CLAUDE.md/README checked, synced, aligned or updated — even if they only say "make sure the docs are up to date after the last 5 commits".  
argument-hint: <num-commits> [feature name or short description]  
effort: high
```

We completed implementing a big change that generalizes our code so we could develop multiple factory pipelines and created a seconds pipeline for running the CI over main as a POC for that generalization.

The development work was done directly on main branch in this commit:

```

❯ git lg

* 200b4d2 - (23 hours ago) Refactor project to support multiple projects - gal (HEAD -> main)

```

We planned the changes in tasks in our docs obsidian vault:

```

features/temporal_factory/Tasks/Sandbox workflow-code imports.md:3:status: done

features/temporal_factory/Tasks/Queue unknown flow resilience.md:3:status: done

features/temporal_factory/Tasks/One job per issue across flows.md:3:status: done

features/temporal_factory/Tasks/Machine-readable dry-run output.md:3:status: done

features/temporal_factory/Tasks/Reject removes flow label.md:3:status: done

features/temporal_factory/Tasks/Dry run cleanup masks error.md:3:status: done

features/temporal_factory/Tasks/Typed label kinds and flow names.md:3:status: done

features/temporal_factory/Tasks/Scripts run stale code.md:3:status: done

features/temporal_factory/Tasks/Flow input type guard.md:3:status: done

  

```

We would like to make sure that all of the changes resulted in updates to the files in our docs obsidian vault, the claude code CALUDE.md context files nested in the project, and the README.md files nested in the projec and that our project context documentation is fully aligned with the real code - otherwise we would like to update the documentation context files. Accuracy is critically important here.

I want you to survey the changes made in a smart way where you fan out haiku 5.5 subagents to read the code and answer simple questions, fan out sonnet 5.5 subagents to answer more challenging questions and validate haiku 5.5 subagents answers based on the rational they presented as part of their answers

A short summary of the task:

1. Accuracy is critically important here - we want our docs and context to be perfectly aligned

2. We should focus the attention in the changes made as part of the relevant commit 200b4d2

3. fan out haiku 5.5 subagents to read the code and answer simple questions with findings that support their answers

4. fan out sonnet 5.5 subagents to answer more challenging questions with findings that support their answers

5. fan out sonnet 5.5 subagents to validate the answers of the haiku 5.5 subagents in step 3 based on the findings they presented as part of their answers