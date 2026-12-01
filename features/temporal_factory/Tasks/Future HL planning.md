- Fine tune the part where the factory decides to not merge and wait for a human CR - so far 3/3 PRs did not ask for a CR. We need to find the threshold and see if we like it
- Implement workflow for CR ping pong with human: 
	- Approver escalated to human CR
	- Human reviewer requested changes and made comments to the PR
	- The request for changes triggers an agent similar to the spec writer that would update the spec or simply extend it following the comments
- Large task flow that would split into smaller tasks after writing the spec
	- potentially recursive i.e. subtasks would be divided to smaller subtasks
	- Should the intake reject with the reason that the task is too big and we should consider submitting it to the large task flow? If so how should we get the answer of the user
- Flow.issue_driven is too github specific
- Detect the PR has conflicts and resolve them
- Stage enum per workflow kind
- Run temporal workflows on a micro vm (instead of docker) and the code base(barav-logistics) and tests would run in docker containers over temporal's micro vm
	- Potential prompt I composed in the past:
	  `We have an issue where we would like to run the target repo dev env using docker but our temporal project also runs on docker and AFAIK it is problematic to run docker container indise a docker container.
  We would like to consider changing our architecture to run temporal services or at least the temporal worker using MicroVMs so we could support target projects that use docker as part of their local dev env
  See this research @"features/temporal_factory/Research/Can MicroVM run docker containers?.md" for additional context.
  I want you to plan such a transition project in a very detailed way in docs under "features/temporal_factory/Tasks/Run temporal in MicroVM" in as many md files and you would like. I expect the end result to
  include a full iplementation plan. I want you to make all of the decisions required for such project and only specify the tradeoffs and motiviations for these decisions`
- Make sure that label values are fully configurable and nothing would break if we change them
- 


## Next tasks in line
- [[Choose a CLI library]]
- Reduce optional values type hints