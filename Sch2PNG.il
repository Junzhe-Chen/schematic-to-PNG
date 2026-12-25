; Sch2PNG for the Virtuoso Schematic Editor
; Keep Sch2PNG.py beside this file. Load this file once in .cdsinit.
; CIW commands: Sch2PNG()  Sch2PNGSettings()  Sch2PNGExportSVG()
; Output: Sch2PNGGetOutputDir()  Sch2PNGSetOutputDir("figures")  Sch2PNGExportTo()
; No bindkeys, standard menu files or third-party triggers are replaced.

; Resolve the renderer while reading this file, independent of the project.
Sch2PNGScript = pcreReplace(pcreCompile("[^/]+$")
  simplifyFilename(get_filename(piport)) "Sch2PNG.py" 1)

unless(boundp('Sch2PNGPython) Sch2PNGPython = "python3")
unless(boundp('Sch2PNGOutputDir) Sch2PNGOutputDir = "")
unless(boundp('Sch2PNGOptions)
  Sch2PNGOptions = makeTable('Sch2PNGOptions nil)
  Sch2PNGOptions['pixels] = 4400
  Sch2PNGOptions['margin] = 32
  Sch2PNGOptions['stroke] = 3.5
  Sch2PNGOptions['color] = "#000000"
  Sch2PNGOptions['fractions] = t
)
unless(boundp('Sch2PNGJobs)
  Sch2PNGJobs = makeTable('Sch2PNGJobs nil)
  Sch2PNGBusy = makeTable('Sch2PNGBusy nil)
)

procedure(Sch2PNGMessage(msg @optional (failed nil))
  printf("Sch2PNG: %s\n" msg)
  hiDisplayAppDBox(
    ?name gensym("Sch2PNGBox")
    ?dboxBanner "Sch2PNG"
    ?dboxText msg
    ?dialogType if(failed then hicErrorDialog else hicInformationDialog)
    ?dialogStyle 'modeless
    ?buttonLayout 'Close
  )
)

; Protect each argument individually, including apostrophes in project paths.
procedure(Sch2PNGQuote(arg)
  strcat("'" pcreReplace(pcreCompile("'") arg "'\"'\"'" 0) "'")
)

procedure(Sch2PNGLog(_cid data)
  printf("%s" data)
)

procedure(Sch2PNGFinished(cid status)
  let((png)
    png = Sch2PNGJobs[cid]
    when(png
      Sch2PNGJobs[cid] = nil
      Sch2PNGBusy[png] = nil
      if(status == 0 && isFile(png) then
        Sch2PNGMessage(strcat("Saved PNG\n" png))
      else
        Sch2PNGMessage(strcat("PNG export failed. The source SVG was saved.\n"
          "See the CIW for details. Check the Python executable in Settings.\n" png) t)
      )
    )
  )
)

procedure(Sch2PNGStart(svg png)
  let((cmd cid)
    cmd = strcat(
      Sch2PNGQuote(Sch2PNGPython) " " Sch2PNGQuote(Sch2PNGScript)
      " " Sch2PNGQuote(svg) " --png " Sch2PNGQuote(png)
      sprintf(nil " --png-width %d --padding %d --line-width %g"
        Sch2PNGOptions['pixels] Sch2PNGOptions['margin] Sch2PNGOptions['stroke])
      " --io-color " Sch2PNGQuote(Sch2PNGOptions['color])
      " --show-wl " if(Sch2PNGOptions['fractions] then "true" else "false")
    )
    cid = ipcBeginProcess(cmd "" 'Sch2PNGLog 'Sch2PNGLog 'Sch2PNGFinished)
    unless(cid error("Sch2PNG: Could not start the Python renderer.\n"))
    Sch2PNGJobs[cid] = png
    Sch2PNGBusy[png] = t
    printf("Sch2PNG: Rendering %s\n" png)
    cid
  )
)

; Resolve typed paths relative to the current project. The file picker,
; in contrast, returns paths relative to its own starting directory.
procedure(Sch2PNGResolveFolder(folder baseDir)
  if(pcreMatchp("^[/~]" folder) then
    simplifyFilename(folder)
  else
    simplifyFilename(strcat(baseDir "/" folder))
  )
)

procedure(Sch2PNGGetOutputDir(@optional (folder Sch2PNGOutputDir))
  unless(stringp(folder) error("Sch2PNG: Expected an output folder string.\n"))
  Sch2PNGResolveFolder(
    if(folder == "" then "assets/cadence-export" else folder)
    simplifyFilename(getWorkingDir())
  )
)

; Keep the original string so relative paths follow changes of project.
; Calling with no argument restores the project default.
procedure(Sch2PNGSetOutputDir(@optional (folder ""))
  let((resolved)
    resolved = Sch2PNGGetOutputDir(folder)
    when(isFile(resolved)
      error("Sch2PNG: Please choose a directory. This is a file: %s\n" resolved)
    )
    Sch2PNGOutputDir = folder
    printf("Sch2PNG: Output folder %s\n" resolved)
    resolved
  )
)

procedure(Sch2PNGPickFolder(folder)
  let((start choice)
    start = Sch2PNGGetOutputDir(folder)
    unless(isDir(start) start = simplifyFilename(getWorkingDir()))
    choice = hiGetExistingDirectory(
      ?caption "Sch2PNG - Choose output folder"
      ?workingDir start ?dirOnly t ?modal t
    )
    when(choice
      ; The modal chooser normally returns a pair (directory "").
      when(listp(choice) choice = car(choice))
      when(listp(choice) choice = car(choice))
      when(stringp(choice)
        Sch2PNGResolveFolder(choice start)
      )
    )
  )
)

procedure(Sch2PNGBrowseFolder()
  let((chosen)
    chosen = Sch2PNGPickFolder(Sch2PNGConfigForm->outputFolder->value)
    when(chosen Sch2PNGConfigForm->outputFolder->value = chosen)
  )
)

procedure(Sch2PNGRun(win makePNG folder)
  let((cv cellName dir base svg png ok)
    unless(win error("Sch2PNG: Activate a schematic window first.\n"))
    cv = geGetWindowCellView(win)
    unless(cv && cv~>cellViewType == "schematic"
      error("Sch2PNG: The current window must display a schematic.\n")
    )
    cellName = cv~>cellName
    unless(stringp(cellName) && cellName != "" && !pcreMatchp("/" cellName)
      error("Sch2PNG: Invalid filename for cell %L.\n" cellName)
    )
    dir = Sch2PNGGetOutputDir(folder)
    when(isFile(dir) error("Sch2PNG: Expected a folder, found a file at %s.\n" dir))
    base = strcat(dir if(pcreMatchp("/$" dir) then "" else "/") cellName)
    svg = strcat(base ".svg")
    png = strcat(base ".png")
    when(Sch2PNGBusy[png]
      error("Sch2PNG: An export is already reading %s. Try again when it finishes.\n" svg)
    )
    when(makePNG && !isFile(Sch2PNGScript)
      error("Sch2PNG: Cannot find the renderer %s. Keep both files together.\n" Sch2PNGScript)
    )
    unless(isDir(dir) createDirHier(dir))
    unless(isDir(dir) error("Sch2PNG: Cannot create %s.\n" dir))
    ok = schExportSVG(
      ?windowId        win
      ?path            svg
      ?background      "white"
      ?foreground      "black"
      ?color           'hiBiColor
      ?grid            'none
      ?drawBBox        nil
      ?honorVisibility t
    )
    unless(ok && isFile(svg) error("Sch2PNG: SVG export failed for %s.\n" svg))
    printf("Sch2PNG: Exported %s/%s/%s to %s\n"
      cv~>libName cellName cv~>viewName svg)
    if(makePNG then
      Sch2PNGStart(svg png)
    else
      Sch2PNGMessage(strcat("Saved SVG\n" svg))
      svg
    )
  )
)

procedure(Sch2PNGDispatch(win makePNG @optional (folder Sch2PNGOutputDir))
  let((result)
    result = errset(Sch2PNGRun(win makePNG folder) t)
    if(result then
      car(result)
    else
      Sch2PNGMessage("Could not start the export. See the CIW for the specific error." t)
      nil
    )
  )
)

procedure(Sch2PNG(@optional (win hiGetCurrentWindow()))
  Sch2PNGDispatch(win t)
)

procedure(Sch2PNGExportSVG(@optional (win hiGetCurrentWindow()))
  Sch2PNGDispatch(win nil)
)

; Capture the source window before opening the picker. Cancel writes nothing.
procedure(Sch2PNGExportTo(@optional (folder nil) (win hiGetCurrentWindow()))
  let((chosen)
    chosen = if(folder then folder else Sch2PNGPickFolder(Sch2PNGOutputDir))
    when(chosen Sch2PNGDispatch(win t chosen))
  )
)

; The form edits session preferences only. Export always samples the window
; at the time of the menu action, even when several editor tabs are open.
procedure(Sch2PNGApplySettings()
  let((f)
    f = Sch2PNGConfigForm
    if(f->pixels->value && f->pixels->value > 0 &&
       f->margin->value && f->margin->value >= 0 &&
       f->stroke->value && f->stroke->value > 0 &&
       pcreMatchp("^#[0-9a-fA-F]{6}$" f->pinColor->value) &&
       f->pythonExe->value != "" &&
       errset(Sch2PNGSetOutputDir(f->outputFolder->value) t) then
      hiSetCallbackStatus(f t)
      Sch2PNGOptions['pixels] = f->pixels->value
      Sch2PNGOptions['margin] = f->margin->value
      Sch2PNGOptions['stroke] = f->stroke->value
      Sch2PNGOptions['color] = f->pinColor->value
      Sch2PNGOptions['fractions] = f->fractions->value
      Sch2PNGPython = f->pythonExe->value
      printf("Sch2PNG: Settings saved for this session.\n")
      t
    else
      hiSetCallbackStatus(f nil)
      Sch2PNGMessage(strcat("Choose a folder or leave it blank for the project default.\n"
        "Check the widths, padding, I/O colour (#RRGGBB) and Python executable.\n"
        "See the CIW for folder errors.") t)
      nil
    )
  )
)

procedure(Sch2PNGSettings()
  unless(boundp('Sch2PNGConfigForm) && Sch2PNGConfigForm
    hiCreateAppForm(
      ?name 'Sch2PNGConfigForm
      ?formTitle "Sch2PNG Settings"
      ?buttonLayout 'OKCancel
      ?callback "Sch2PNGApplySettings()"
      ?dontBlock t
      ?fields list(
        hiCreateStringField(?name 'outputFolder ?prompt "Output folder (blank = default)" ?value "")
        hiCreateButton(?name 'browseFolder ?buttonText "Browse..."
                       ?callback "Sch2PNGBrowseFolder()")
        hiCreateButton(?name 'resetFolder ?buttonText "Use Project Default"
                       ?callback "Sch2PNGConfigForm->outputFolder->value = \"\"")
        hiCreateIntField(?name 'pixels ?prompt "PNG width (pixels)" ?value 4400)
        hiCreateIntField(?name 'margin ?prompt "Padding (SVG units)" ?value 32)
        hiCreateFloatField(?name 'stroke ?prompt "Line width (SVG units)" ?value 3.5)
        hiCreateStringField(?name 'pinColor ?prompt "I/O colour (#RRGGBB)" ?value "#000000")
        hiCreateBooleanButton(?name 'fractions ?buttonText "Show transistor W/L fractions" ?value t)
        hiCreateStringField(?name 'pythonExe ?prompt "Python executable" ?value "python3")
      )
    )
  )
  unless(hiIsFormDisplayed(Sch2PNGConfigForm)
    Sch2PNGConfigForm->outputFolder->value = Sch2PNGOutputDir
    Sch2PNGConfigForm->pixels->value = Sch2PNGOptions['pixels]
    Sch2PNGConfigForm->margin->value = Sch2PNGOptions['margin]
    Sch2PNGConfigForm->stroke->value = Sch2PNGOptions['stroke]
    Sch2PNGConfigForm->pinColor->value = Sch2PNGOptions['color]
    Sch2PNGConfigForm->fractions->value = Sch2PNGOptions['fractions]
    Sch2PNGConfigForm->pythonExe->value = Sch2PNGPython
    hiDisplayForm(Sch2PNGConfigForm)
  )
)

; Let the Design Editor merge our pulldown with the other menu triggers.
procedure(Sch2PNGMenuTrigger(_args)
  unless(boundp('Sch2PNGMainMenu) && Sch2PNGMainMenu
    hiCreatePulldownMenu('Sch2PNGMainMenu "Sch2PNG"
      list(
        hiCreateMenuItem(?name 'Sch2PNGDoPNG ?itemText "Export PNG"
                         ?callback "Sch2PNG()")
        hiCreateMenuItem(?name 'Sch2PNGChoosePNG ?itemText "Export PNG To..."
                         ?callback "Sch2PNGExportTo()")
        hiCreateMenuItem(?name 'Sch2PNGDoSVG ?itemText "Export SVG Only"
                         ?callback "Sch2PNGExportSVG()")
        hiCreateMenuItem(?name 'Sch2PNGPrefs ?itemText "Settings..."
                         ?callback "Sch2PNGSettings()")
      )
    )
  )
  list(Sch2PNGMainMenu)
)

procedure(Sch2PNGRegister(appName)
  let((info)
    info = car(errset(deGetAppInfo(appName) nil))
    unless(info && member('Sch2PNGMenuTrigger info->userMenuTrigList)
      deRegUserTriggers(appName nil 'Sch2PNGMenuTrigger)
    )
  )
)

Sch2PNGRegister("schematic")
; Extra editors are install-dependent. The standard editor is registered above.
foreach(appName list("schematicXL" "analogArtist-schematic" "adexl-schematic")
  errset(Sch2PNGRegister(appName) nil)
)
printf("Sch2PNG loaded. Open a schematic tab to use the Sch2PNG menu.\n")
