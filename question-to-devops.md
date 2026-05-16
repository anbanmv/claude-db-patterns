# Questions for DevOps — db-mr-review integration

**Where to put the file**
1. Which repo do the AI review prompts or rules live in — can you share the link or folder path so I know where to drop the file?
2. Is there a specific folder inside that repo where these kinds of files go?

**How the output looks**
3. Does the current AI reviewer follow a particular layout when it posts its findings as an MR comment — for example, does it use specific headings or labels? The db-mr-review command posts a findings table with Critical / Warning / Suggestion labels. Should it match the existing layout, or is it fine as its own separate section?
4. Is there a limit on how long the AI reviewer's comment can be? Some pipelines cut off responses that are too long.

**What the pipeline does with the findings**
5. Does the pipeline just post the review as a comment for people to read, or does it also take actions based on the findings — for example, automatically blocking the merge if something critical is found, or sending a Slack alert? This will help me decide whether the command needs to output its findings in a format that a script can process, in addition to the human-readable comment.

**Which databases are in use**
6. Which databases do your projects use — for example MySQL, PostgreSQL, MongoDB? This helps me confirm the review covers the right databases for your codebase.
