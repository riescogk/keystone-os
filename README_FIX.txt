Keystone Word table reader: COM failure hotfix.
Stop the local server (Ctrl+C), extract this ZIP into your Keystone repo root (-Force), restart run_smart_review.cmd.

If the Microsoft Word COM step still fails, export the EXACT .doc report from Microsoft Word to PDF using File > Save As/Export > PDF. Upload Word + Excel + this PDF in the optional PDF input and leave 'Read tables as they appear in Word' checked.

No changes to production app; patch contains only four Python/PowerShell files and this readme.
