# Clean up Gmail

Star a message or mark it **Important** to keep it on every cleanup run.
Either marker is enough, even in Spam. The command also respects the
`RetainForever` label from the earlier guide and skips drafts and Trash.
It checks each message separately, so an old reply can go to Trash while
a starred reply in the same conversation stays.

Save any files or records you need long term outside the mailbox first.
The default policy covers **all mail**, including archived and sent mail.
It moves messages to Trash only when they are **older than 365 days**.
A message exactly 365 days old stays. The calculation uses Gmail's
[internal timestamp](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages)
and 24-hour days.

## Preview and apply

1. Have the account owner enable the Gmail API and supply a current OAuth
   access token for the intended mailbox through the `GMAIL_ACCESS_TOKEN`
   environment variable. Use the
   [Gmail scope](https://developers.google.com/workspace/gmail/api/auth/scopes)
   `https://www.googleapis.com/auth/gmail.readonly` for a read-only preview
   or `https://www.googleapis.com/auth/gmail.modify` to apply changes.
   Keep tokens out of files, command arguments and version control.
2. From the repository root, preview the default policy. The command prints
   a count and makes no changes.

   ```sh
   uv run python -m assetutilities.cli.email_cleanup
   ```

3. To change the policy, use positive whole days. For example, preview a
   180-day limit with a separate 7-day limit for messages already in Spam.
   Without `--spam-days`, Spam follows `--days`.

   ```sh
   uv run python -m assetutilities.cli.email_cleanup --days 180 --spam-days 7
   ```

4. Review the count and your protected messages. Add `--apply` to the
   command you previewed to [move matches to Trash](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/trash).
   For the default 365-day policy, run

   ```sh
   uv run python -m assetutilities.cli.email_cleanup --apply
   ```

Each run searches again and checks current labels before moving a message.
If a run stops partway through, check Trash and rerun the preview with a
valid token. The command never empties Trash. Repeat periodically as messages
age. Gmail's [incoming filters](https://support.google.com/mail/answer/6579)
do not schedule a cleanup when an existing message crosses the age limit.

## Reduce spam over time

- Use [Report spam](https://support.google.com/mail/answer/1366858) on unwanted
  messages in the inbox to help Gmail recognize similar mail. Moving an old
  message to Trash does not report it as spam.
- Check Spam for mistakes and choose **Not spam** on legitimate messages.
  Restore wanted mail from Trash too. Gmail [automatically deletes mail in
  Spam and Trash after 30 days](https://support.google.com/mail/answer/7015314).
  Cleanup protections cannot override Gmail's own deletion policy.
