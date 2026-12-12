# First check on the merged preview (22:39): not counted

The run failed at `ecu-network` with `AUTOVERSE_CONTAINER_NOT_RUNNING_backbone`. Cleanup was unknown
for the hub container, which was stopped by hand afterwards.

Cause (consumer finding TF-006): the twin containers had just been recreated (`twin_ctl remove/create`)
after the storage migration, and the preview enrolled them before they had ever started. Docker
rewrites `HostConfig.OomKillDisable` (false -> null) at a container's first start, which changes the
enrolled configuration digest (f6ff7847… -> 3e43ca68…). The provider then rightly refused the started
container as changed. A throwaway container from the same image reproduced the change. The twin was
started and stopped once, and the preview was relaunched so that it re-enrolled.
