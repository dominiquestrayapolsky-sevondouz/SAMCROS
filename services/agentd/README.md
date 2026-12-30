# agentd

The agent runtime is not implemented in Genesis v0.2. The design constraint is least privilege: agents run as isolated user-space tasks with explicit capabilities. No agent receives unrestricted kernel access.
