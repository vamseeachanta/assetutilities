- The structure organizer reports a directory at either document path as an error
  during preview and execution. Without `--force`, it preserves documents created
  by another writer during publication. If the filesystem cannot create a hard
  link, the organizer reports an error and leaves the destination alone.
