#!/usr/bin/env python
"""
patch-obitview-aipsbox.py -- fix ObitView's "File > Open AIPS" dialog.

Usage:  python patch-obitview-aipsbox.py <ObitView source dir>

Applied by build-obitview.sh before configure; safe to run repeatedly (each
file carries a marker once patched).

Problems fixed (all in upstream Obit, not specific to the pixi build):

 1. SEGFAULT: the dialog shell is created with XmNdeleteResponse=XmDESTROY,
    so closing it with the window-manager close button frees the widget, but
    AIPSFileBoxActive stays 1 and AFBdia.dialog dangles.  The next
    File > Open AIPS takes the "reuse" path and calls XtIsRealized() on freed
    memory -> "Segmentation fault: 11".  Fix: a destroy callback that resets
    the state, and a NULL guard on the reuse path.

 2. "DOES NOTHING": the directory field is pre-filled with the placeholder
    "specify AIPS directory" plus ~50 blanks.  Unless the user deletes all of
    it, pressing Return silently returns (field starts with the placeholder)
    or looks in ".../DA01/specify AIPS directory/".  Fix: start the field
    empty, strip any leftover placeholder text and surrounding blanks, and
    bound the length copied into the 104-byte line[] buffer.

 3. Pressing Return twice appends duplicate catalog entries to the list.
    Fix: clear the list before refilling it.

 4. AFBOpenButCB frees the directory string and then calls
    FStrngFill(AIPS_dir, NULL) (a no-op), so Open only works if Return was
    pressed first.  Fix: re-run the directory handler from Open.

 5. Open with nothing selected tries to load a blank name, seq 0 and shows a
    confusing "Could not find AIPS MA file" error.  Fix: explain what to do.
"""
import re, sys, os

MARK = "/* obit-dev: AIPS dialog patch applied */"
src = sys.argv[1]


def patch(path, edits):
    text = open(path).read()
    if MARK in text:
        print(f"[patch-aipsbox] {os.path.basename(path)}: already patched")
        return
    for desc, pattern, repl in edits:
        new, n = re.subn(pattern, repl, text, count=1, flags=re.S)
        if n != 1:
            sys.exit(f"[patch-aipsbox] ERROR: {os.path.basename(path)}: anchor not found for: {desc}")
        text = new
        print(f"[patch-aipsbox] {os.path.basename(path)}: {desc}")
    open(path, "w").write(MARK + "\n" + text)


# --------------------------------------------------------------------------
NEWDIR_BODY = r'''  /* obit-dev: tolerate leftover placeholder text and surrounding blanks */
  {
    gchar *ph = strstr (value, "specify AIPS directory");
    gchar *v;
    if (ph) memset (ph, ' ', strlen ("specify AIPS directory"));
    ObitTrimTrail (value);  /* cut trailing blanks */
    v = value;
    while ((*v==' ') || (*v=='\t')) v++;
    if (*v==0) {XtFree(value); return;}   /* blank: nothing to do */
    if (v[0]!='/') {
      MessageShow ("You must specify a full path");
      XtFree(value); return;
    }
    if (strlen(v) > 100) {
      MessageShow ("AIPS directory path too long (max 100 characters)");
      XtFree(value); return;
    }
    /* Add slash to be sure */
    if (v[strlen(v)-1]!='/') sprintf(line,"%s/", v);
    else sprintf(line,"%s", v);
    XmTextFieldSetString (text_w, line);   /* show the cleaned-up path */
  }
'''

patch(os.path.join(src, "src", "AIPSfilebox.c"), [
    ("forward-declare NewADirCB (now called from AFBOpenButCB) + <string.h>",
     r"(int AIPSFileBoxActive = 0;\n)",
     lambda m: m.group(1) +
               "#include <string.h>  /* obit-dev: strstr, memset */\n"
               "static void NewADirCB (Widget text_w, XtPointer clientData, XtPointer callData);\n"),

    ("NewADirCB: strip placeholder text, bound path length",
     r"  /\* Just return if blank \*/.*?  else sprintf\(line,\"%s\", value\);\n",
     lambda m: NEWDIR_BODY),

    ("NewADirCB: clear list before refilling",
     r"(  /\* Loop over images \*/)",
     lambda m: "  XmListDeleteAllItems (AFBdia.SList);  /* obit-dev: no duplicates */\n" + m.group(1)),

    ("AFBOpenButCB: save directory via NewADirCB instead of FStrngFill(NULL)",
     r"  if \(value\) \{XtFree\(value\);\} value = NULL;\n\n  /\* Save info from dialog \*/\n"
     r"  FStrngFill \(AFBdia\.AIPS_dir, value\);\n  if \(value\) \{XtFree\(value\);\} value = NULL;\n",
     lambda m: "  if (value) {XtFree(value);} value = NULL;\n\n"
               "  /* Save info from dialog - obit-dev: directory parsed/saved by NewADirCB */\n"
               "  NewADirCB (AFBdia.dir, (XtPointer)&AFBdia, (XtPointer)&AFBdia);\n"),

    ("add destroy callback that resets dialog state",
     r"(/\*\*\n \* Dialog box for selecting an AIPS image)",
     lambda m: "/* obit-dev: window-manager close destroys the shell; forget it */\n"
               "static void AFBDestroyCB (Widget w, XtPointer clientData, XtPointer callData)\n"
               "{\n"
               "  if (w == AFBdia.dialog) {\n"
               "    AFBdia.dialog = NULL;\n"
               "    AIPSFileBoxActive = 0;\n"
               "  }\n"
               "} /* end AFBDestroyCB */\n\n" + m.group(1)),

    ("reuse path: never touch a destroyed dialog",
     r"  if \(AIPSFileBoxActive\) \{",
     lambda m: "  if (AIPSFileBoxActive && AFBdia.dialog) {  /* obit-dev: guard */"),

    ("start with an empty directory field instead of the placeholder",
     r"(  FStrngFill \(AFBdia\.AIPS_dir, image->AIPSDir->sp\);\n)",
     lambda m: m.group(1) +
               "  if (!strncmp (AFBdia.AIPS_dir->sp, \"specify AIPS\", 12))  /* obit-dev */\n"
               "    FStrngFill (AFBdia.AIPS_dir, \"\");\n"),

    ("register destroy callback on the dialog shell",
     r"(\t\t\t\t\tXmNdeleteResponse, XmDESTROY,\n\t\t\t\t\tNULL\);\n)",
     lambda m: m.group(1) +
               "  XtAddCallback (AFBdia.dialog, XmNdestroyCallback, AFBDestroyCB, NULL); /* obit-dev */\n"),
])

patch(os.path.join(src, "src", "menu.c"), [
    ("AFileOKCB: explain instead of loading a blank selection",
     r"(void AFileOKCB \(Widget filebox, XtPointer clientData, XtPointer callData\)\n\{.*?"
     r"  IDdata = AFBdia->IDdata;\n)",
     lambda m: m.group(1) +
               "  /* obit-dev: nothing selected -> say what to do */\n"
               "  if ((AFBdia->AName==NULL) || (AFBdia->AName->sp==NULL) ||\n"
               "      (AFBdia->AName->sp[0]==' ') || (AFBdia->AName->sp[0]==0)) {\n"
               "    MessageShow (\"No AIPS image selected: type the AIPS directory, press Return, \"\n"
               "                 \"then click an image in the list before Open\");\n"
               "    return;\n"
               "  }\n"),
])
print("[patch-aipsbox] done")
