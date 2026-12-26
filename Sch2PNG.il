; Sch2PNG for the Virtuoso Schematic Editor
; Keep Sch2PNG.py beside this file. Load this file once in .cdsinit.
; CIW commands: Sch2PNG()  Sch2PNGSettings()  Sch2PNGExportSVG()  Sch2PNGCancel()
; Output: Sch2PNGGetOutputDir()  Sch2PNGSetOutputDir("figures")  Sch2PNGExportTo()
; No bindkeys, standard menu files or third-party triggers are replaced.

; Resolve the renderer while reading this file, independent of the project.
Sch2PNGScript = pcreReplace(pcreCompile("[^/]+$")
  simplifyFilename(get_filename(piport)) "Sch2PNG.py" 1)

unless(boundp('Sch2PNGPython) Sch2PNGPython = "python3")
unless(boundp('Sch2PNGOutputDir) Sch2PNGOutputDir = "")
unless(boundp('Sch2PNGOutputName) Sch2PNGOutputName = "")
unless(boundp('Sch2PNGFontFile) Sch2PNGFontFile = "")
unless(boundp('Sch2PNGOptions)
  Sch2PNGOptions = makeTable('Sch2PNGOptions nil)
  Sch2PNGOptions['pixels] = 4400
  Sch2PNGOptions['margin] = 32
  Sch2PNGOptions['stroke] = 3.5
  ; Okabe–Ito accents on white, with neutral port names and instance pins.
  Sch2PNGOptions['color] = "#D55E00"
  Sch2PNGOptions['ioLabelColor] = "#222222"
  Sch2PNGOptions['fractions] = t
  Sch2PNGOptions['showWLUnits] = nil
  Sch2PNGOptions['showComponentValues] = nil
  Sch2PNGOptions['fingers] = nil
  Sch2PNGOptions['multiplier] = nil
  Sch2PNGOptions['hideBody] = nil
  Sch2PNGOptions['showPortsOnNode] = nil
  Sch2PNGOptions['ignoreDisabled] = nil
  Sch2PNGOptions['annotationBold] = nil
  Sch2PNGOptions['transparentBackground] = nil
)
; Migrate an existing session without overwriting its I/O colour preference.
unless(Sch2PNGOptions['instanceColor] Sch2PNGOptions['instanceColor] = "#222222")
unless(Sch2PNGOptions['ioLabelColor] Sch2PNGOptions['ioLabelColor] = Sch2PNGOptions['color])
unless(Sch2PNGOptions['textScale] Sch2PNGOptions['textScale] = 100.0)
unless(Sch2PNGOptions['annotationColor] Sch2PNGOptions['annotationColor] = "#0072B2")
; A separate migration marker distinguishes a saved nil preference from an
; option absent in older sessions. Reloading must preserve background=off.
unless(boundp('Sch2PNGBackgroundInitialized)
  Sch2PNGOptions['annotationBackground] = t
  Sch2PNGBackgroundInitialized = t
)
; Default new sessions to optimized placement; keep a saved nil on reload.
unless(boundp('Sch2PNGPlacementInitialized)
  Sch2PNGOptions['optimizeAnnotations] = t
  Sch2PNGPlacementInitialized = t
)
; Default power-port insertion off; preserve an explicit nil on reload.
unless(boundp('Sch2PNGPowerPortInitialized)
  Sch2PNGOptions['ignorePowerPort] = t
  Sch2PNGPowerPortInitialized = t
)
unless(boundp('Sch2PNGJobs) Sch2PNGJobs = makeTable('Sch2PNGJobs nil))
unless(boundp('Sch2PNGBusy) Sch2PNGBusy = makeTable('Sch2PNGBusy nil))
unless(boundp('Sch2PNGJobInputs) Sch2PNGJobInputs = makeTable('Sch2PNGJobInputs nil))
unless(boundp('Sch2PNGJobDirs) Sch2PNGJobDirs = makeTable('Sch2PNGJobDirs nil))
unless(boundp('Sch2PNGJobLabels) Sch2PNGJobLabels = makeTable('Sch2PNGJobLabels nil))
unless(boundp('Sch2PNGCancelled) Sch2PNGCancelled = makeTable('Sch2PNGCancelled nil))

; Rebuild changed UI definitions on reload. Existing editor windows may still
; display their old menu; opening a fresh schematic tab installs the new menu.
unless(boundp('Sch2PNGUIRevision) && Sch2PNGUIRevision == 13
  when(boundp('Sch2PNGConfigForm) && Sch2PNGConfigForm
    when(hiIsFormDisplayed(Sch2PNGConfigForm) hiFormCancel(Sch2PNGConfigForm))
    ; Cadence's form deletion API is hiDeleteForm. Only clear our cached
    ; handle after deletion succeeds; mapped forms/callbacks can prevent it.
    unless(hiDeleteForm(Sch2PNGConfigForm)
      error("Sch2PNG: Close Settings, then reload Sch2PNG.il from the CIW.\n")
    )
  )
  Sch2PNGConfigForm = nil
  Sch2PNGMainMenu = nil
  Sch2PNGUIRevision = 13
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

procedure(Sch2PNGRemoveFile(path)
  when(stringp(path) && isFile(path) errset(deleteFile(path) t))
)

procedure(Sch2PNGRemoveJobDir(path)
  when(stringp(path) && isDir(path) errset(deleteDir(path) t))
)

procedure(Sch2PNGFinished(cid status)
  let((png cancelled)
    png = Sch2PNGJobs[cid]
    when(png
      cancelled = Sch2PNGCancelled[cid]
      Sch2PNGRemoveFile(Sch2PNGJobInputs[cid])
      Sch2PNGRemoveFile(Sch2PNGJobLabels[cid])
      Sch2PNGRemoveJobDir(Sch2PNGJobDirs[cid])
      Sch2PNGJobDirs[cid] = nil
      Sch2PNGJobInputs[cid] = nil
      Sch2PNGJobLabels[cid] = nil
      Sch2PNGCancelled[cid] = nil
      Sch2PNGJobs[cid] = nil
      Sch2PNGBusy[png] = nil
      cond(
        (cancelled Sch2PNGMessage(strcat("PNG export cancelled. The source SVG was saved.\n" png)))
        (status == 0 && isFile(png) Sch2PNGMessage(strcat("Saved PNG\n" png)))
        (t Sch2PNGMessage(strcat("PNG export failed. The source SVG was saved.\n"
          "See the specific renderer error above in the CIW.\n" png) t))
      )
    )
  )
)

; Keep the busy flag until the process really exits. This prevents a cancelled
; job from racing a replacement export and writing over its result.
procedure(Sch2PNGCancel()
  let((count result)
    count = 0
    foreach(cid Sch2PNGJobs
      when(Sch2PNGJobs[cid] && !Sch2PNGCancelled[cid]
        Sch2PNGCancelled[cid] = t
        result = errset(ipcKillProcess(cid) t)
        cond(
          (result && car(result) count = count + 1)
          (result
            ; Already expired: allow the normal pending callback to report it.
            Sch2PNGCancelled[cid] = nil)
          (t
            Sch2PNGCancelled[cid] = nil
            printf("Sch2PNG: Could not cancel %s. See the CIW error.\n" Sch2PNGJobs[cid]))
        )
      )
    )
    printf("Sch2PNG: Requested cancellation of %d export(s).\n" count)
    count
  )
)

procedure(Sch2PNGStart(svg png labels jobDir)
  let((cmd cid)
    ; exec makes the IPC child the renderer itself, so cancellation stops it.
    cmd = strcat("exec "
      Sch2PNGQuote(Sch2PNGPython) " " Sch2PNGQuote(Sch2PNGScript)
      " " Sch2PNGQuote(svg) " --png " Sch2PNGQuote(png)
      sprintf(nil " --png-width %d --padding %d --line-width %g --text-scale %g"
        Sch2PNGOptions['pixels] Sch2PNGOptions['margin] Sch2PNGOptions['stroke]
        Sch2PNGOptions['textScale] / 100.0)
      " --io-color " Sch2PNGQuote(Sch2PNGOptions['color])
      " --io-label-color " Sch2PNGQuote(Sch2PNGOptions['ioLabelColor])
      " --instance-port-color " Sch2PNGQuote(Sch2PNGOptions['instanceColor])
      " --annotation-color " Sch2PNGQuote(Sch2PNGOptions['annotationColor])
      " --bold-annotations " if(Sch2PNGOptions['annotationBold] then "true" else "false")
      " --annotation-background " if(Sch2PNGOptions['annotationBackground] then "true" else "false")
      " --optimize-annotations " if(Sch2PNGOptions['optimizeAnnotations] then "true" else "false")
      " --transparent-background " if(Sch2PNGOptions['transparentBackground] then "true" else "false")
      " --show-wl " if(Sch2PNGOptions['fractions] then "true" else "false")
      " --show-wl-units " if(Sch2PNGOptions['showWLUnits] then "true" else "false")
      " --show-component-values " if(Sch2PNGOptions['showComponentValues] then "true" else "false")
      " --show-fingers " if(Sch2PNGOptions['fingers] then "true" else "false")
      " --show-multiplier " if(Sch2PNGOptions['multiplier] then "true" else "false")
      " --hide-body " if(Sch2PNGOptions['hideBody] then "true" else "false")
      " --show-ports-on-node " if(Sch2PNGOptions['showPortsOnNode] then "true" else "false")
      " --ignore-power-port " if(Sch2PNGOptions['ignorePowerPort] then "true" else "false")
      " --ignore-disabled " if(Sch2PNGOptions['ignoreDisabled] then "true" else "false")
      " --show-instance-number " if(Sch2PNGOptions['instanceNumber] then "true" else "false")
      " --show-instance-name " if(Sch2PNGOptions['instanceName] then "true" else "false")
      " --instance-labels " Sch2PNGQuote(labels)
    )
    when(Sch2PNGFontFile != ""
      cmd = strcat(cmd " --font-file " Sch2PNGQuote(simplifyFilename(Sch2PNGFontFile)))
    )
    cid = ipcBeginProcess(cmd "" 'Sch2PNGLog 'Sch2PNGLog 'Sch2PNGFinished)
    unless(cid error("Sch2PNG: Could not start the Python renderer.\n"))
    Sch2PNGJobs[cid] = png
    Sch2PNGJobInputs[cid] = svg
    Sch2PNGJobLabels[cid] = labels
    Sch2PNGJobDirs[cid] = jobDir
    Sch2PNGBusy[png] = t
    printf("Sch2PNG: Rendering %s\n" png)
    cid
  )
)

; Database metadata distinguishes the identifier (M0/I3) from cell/model text.
; TSV is deliberately simple; control characters cannot form extra records.
procedure(Sch2PNGLabelRecord(port role value)
  when(stringp(value) && value != ""
    when(pcreMatchp("[\t\r\n]" value)
      error("Sch2PNG: Instance label contains a tab or newline: %L\n" value)
    )
    fprintf(port "%s\t%s\n" role value)
  )
)

procedure(Sch2PNGWriteLabels(cv path)
  let((port cdfResult cdf)
    port = outfile(path)
    unless(port error("Sch2PNG: Cannot write instance metadata: %s\n" path))
    unwindProtect(
      progn(
        ; This marker certifies that the Cadence database was checked and
        ; explicit nlAction=ignore instances were removed from the snapshot.
        when(Sch2PNGOptions['ignoreDisabled]
          fprintf(port "filtered\tnlAction=ignore\n")
        )
        foreach(inst cv~>instances
          when(Sch2PNGOptions['instanceNumber]
            Sch2PNGLabelRecord(port "number" inst~>name)
          )
          when(Sch2PNGOptions['instanceName]
            Sch2PNGLabelRecord(port "name" inst~>cellName)
            cdfResult = errset(cdfGetInstCDF(inst) nil)
            cdf = if(cdfResult then car(cdfResult) else nil)
            when(cdf && cdf->model
              Sch2PNGLabelRecord(port "name" cdf->model->value)
            )
          )
        )
      )
      close(port)
    )
    path
  )
)

procedure(Sch2PNGIsDisabled(inst)
  inst~>nlAction == "ignore"
)

; Only call this on the private export copy. Refresh connectivity before
; examining net ownership, and stop rather than prune using stale data.
procedure(Sch2PNGExtractConnections(cv)
  schExtractConn(cv)
  unless(dbIsConnCurrent(cv)
    error("Sch2PNG: Cannot refresh connectivity in the temporary export copy.\n")
  )
)

; Remember figures, not net IDs/names: extraction can rebuild or rename nets.
; Existing unrelated floating wires must not be removed by this option.
procedure(Sch2PNGDisabledNetFigures(cv)
  let((affected)
    affected = makeTable('Sch2PNGAffectedFigures nil)
    foreach(inst cv~>instances
      when(Sch2PNGIsDisabled(inst)
        foreach(instTerm inst~>instTerms
          when(instTerm~>net
            foreach(fig instTerm~>net~>figs affected[fig] = t)
          )
        )
      )
    )
    affected
  )
)

; Physical pin positions must not depend on instTerms: ignored instances may
; have no extracted connection records. Also handle symbol pin figures that
; are drawn directly on the pin/drawing layer.
procedure(Sch2PNGInstancePinBoxes(inst)
  let((boxes figs)
    foreach(term inst~>master~>terminals
      foreach(pin term~>pins
        figs = pin~>figs
        unless(figs when(pin~>fig figs = list(pin~>fig)))
        foreach(fig figs
          when(fig~>bBox
            boxes = cons(dbTransformBBox(fig~>bBox inst~>transform) boxes)
          )
        )
      )
    )
    foreach(fig inst~>master~>shapes
      when(fig~>layerName == "pin" && fig~>purpose == "drawing" && fig~>bBox
        boxes = cons(dbTransformBBox(fig~>bBox inst~>transform) boxes)
      )
    )
    boxes
  )
)

procedure(Sch2PNGPointInBox(point box)
  xCoord(point) >= xCoord(car(box)) - 1e-9 &&
  xCoord(point) <= xCoord(cadr(box)) + 1e-9 &&
  yCoord(point) >= yCoord(car(box)) - 1e-9 &&
  yCoord(point) <= yCoord(cadr(box)) + 1e-9
)

procedure(Sch2PNGWireNode(net point)
  let((x y)
    x = xCoord(point)
    y = yCoord(point)
    when(abs(x) < 0.5e-9 x = 0.0)
    when(abs(y) < 0.5e-9 y = 0.0)
    sprintf(nil "%s|%.9f,%.9f" net x y)
  )
)

; Return the position along a segment, or nil when the point is off it.
procedure(Sch2PNGSegmentPosition(point start finish)
  let((dx dy px py span fraction)
    dx = xCoord(finish) - xCoord(start)
    dy = yCoord(finish) - yCoord(start)
    px = xCoord(point) - xCoord(start)
    py = yCoord(point) - yCoord(start)
    span = dx*dx + dy*dy
    when(span > 1e-18
      fraction = (px*dx + py*dy) / span
      when(fraction >= -1e-9 && fraction <= 1.0 + 1e-9 &&
           abs(px*dy - py*dx) <= 1e-9 * max(1.0 sqrt(span))
        max(0.0 min(1.0 fraction))
      )
    )
  )
)

; Conservative contact points for unfamiliar wire geometry. Preserve the
; contact itself instead of protecting an otherwise removable whole branch.
procedure(Sch2PNGWireBoxContacts(points box)
  let((contacts previous dx dy fraction point)
    foreach(finish points
      when(Sch2PNGPointInBox(finish box) contacts = cons(finish contacts))
      when(previous
        dx = xCoord(finish) - xCoord(previous)
        dy = yCoord(finish) - yCoord(previous)
        when(abs(dx) > 1e-12
          foreach(x list(xCoord(car(box)) xCoord(cadr(box)))
            fraction = (x - xCoord(previous)) / dx
            point = list(x yCoord(previous) + fraction*dy)
            when(fraction >= 0.0 && fraction <= 1.0 && Sch2PNGPointInBox(point box)
              contacts = cons(point contacts)
            )
          )
        )
        when(abs(dy) > 1e-12
          foreach(y list(yCoord(car(box)) yCoord(cadr(box)))
            fraction = (y - yCoord(previous)) / dy
            point = list(xCoord(previous) + fraction*dx y)
            when(fraction >= 0.0 && fraction <= 1.0 && Sch2PNGPointInBox(point box)
              contacts = cons(point contacts)
            )
          )
        )
      )
      previous = finish
    )
    contacts
  )
)

; Pure geometry: records are (wireId netKey points). Return changed wires as
; (wireId retainedPoints); nil points means delete the whole wire. Net-qualified
; nodes keep crossing, electrically distinct nets separate. Split at actual
; vertices and pin positions, including T junctions inside a long wire.
procedure(Sch2PNGPruneWireData(records seeds protected)
  let((nodes groupPoints edges adjacent wireEdges removed keepNodes queue
        edgeCount net point key previous breaks fraction ordered start finish
        firstKey lastKey edgeId edge other active plans ids chains chain changed
        pending nextQueue seedKey trace keepBranch done progress)
    nodes = makeTable('Sch2PNGWireNodes nil)
    groupPoints = makeTable('Sch2PNGWireGroups nil)
    edges = makeTable('Sch2PNGWireEdges nil)
    adjacent = makeTable('Sch2PNGWireAdjacency nil)
    wireEdges = makeTable('Sch2PNGWireOrder nil)
    removed = makeTable('Sch2PNGRemovedEdges nil)
    keepNodes = makeTable('Sch2PNGProtectedNodes nil)
    edgeCount = 0
    ; A bus/member tap can have distinct net IDs. Keep such contacts as
    ; barriers instead of treating them as either disconnected or merged.
    foreach(record records
      foreach(point caddr(record)
        foreach(otherRecord records
          unless(cadr(record) == cadr(otherRecord)
            previous = nil
            foreach(finish caddr(otherRecord)
              when(previous && Sch2PNGSegmentPosition(point previous finish) != nil
                protected = cons(point protected)
              )
              previous = finish
            )
          )
        )
      )
    )
    foreach(record records
      net = cadr(record)
      foreach(point caddr(record)
        key = Sch2PNGWireNode(net point)
        unless(nodes[key]
          nodes[key] = point
          groupPoints[net] = cons(point groupPoints[net])
        )
      )
    )
    foreach(net groupPoints
      foreach(point append(seeds protected)
        key = Sch2PNGWireNode(net point)
        unless(nodes[key]
          nodes[key] = point
          groupPoints[net] = cons(point groupPoints[net])
        )
      )
      foreach(point protected keepNodes[Sch2PNGWireNode(net point)] = t)
      foreach(point seeds queue = cons(Sch2PNGWireNode(net point) queue))
    )
    foreach(record records
      net = cadr(record)
      previous = nil
      foreach(point caddr(record)
        when(previous
          breaks = nil
          foreach(candidate groupPoints[net]
            fraction = Sch2PNGSegmentPosition(candidate previous point)
            when(fraction != nil breaks = cons(list(fraction candidate) breaks))
          )
          ordered = sort(breaks lambda((a b) car(a) < car(b)))
          start = nil
          foreach(item ordered
            finish = cadr(item)
            when(start
              firstKey = Sch2PNGWireNode(net start)
              lastKey = Sch2PNGWireNode(net finish)
              unless(firstKey == lastKey
                edgeCount = edgeCount + 1
                edges[edgeCount] = list(car(record) firstKey lastKey start finish)
                adjacent[firstKey] = cons(edgeCount adjacent[firstKey])
                adjacent[lastKey] = cons(edgeCount adjacent[lastKey])
                wireEdges[car(record)] = cons(edgeCount wireEdges[car(record)])
              )
            )
            start = finish
          )
        )
        previous = point
      )
    )
    ; Preflight a complete leaf branch before deleting it. A direct connection
    ; from a removed instance to a surviving pin remains useful in the drawing,
    ; including its labels. Stop at the first pin/contact or shared junction.
    ; Evaluate each wave against the same graph so multiple removed leaves do
    ; not depend on queue order; an exposed trunk leading to a live pin stays.
    while(queue
      pending = makeTable('Sch2PNGPendingWireEdges nil)
      nextQueue = nil
      foreach(seedKey queue
        unless(keepNodes[seedKey]
          active = setof(id adjacent[seedKey] !removed[id])
          when(length(active) == 1
            key = seedKey
            edgeId = car(active)
            trace = nil
            keepBranch = nil
            done = nil
            while(!done
              trace = cons(edgeId trace)
              edge = edges[edgeId]
              key = if(cadr(edge) == key then caddr(edge) else cadr(edge))
              if(keepNodes[key] then
                keepBranch = t
                done = t
              else
                active = setof(id adjacent[key] !removed[id])
                if(length(active) == 2 then
                  other = car(setof(id active id != edgeId))
                  if(member(other trace) then
                    ; Preserve unfamiliar cyclic topology conservatively.
                    keepBranch = t
                    done = t
                  else
                    edgeId = other
                  )
                else
                  done = t
                )
              )
            )
            unless(keepBranch
              foreach(id trace pending[id] = t)
              nextQueue = cons(key nextQueue)
            )
          )
        )
      )
      progress = nil
      foreach(id pending
        unless(removed[id]
          removed[id] = t
          progress = t
        )
      )
      queue = if(progress then nextQueue else nil)
    )
    foreach(record records
      ids = reverse(wireEdges[car(record)])
      changed = exists(id ids removed[id])
      when(changed
        chains = nil
        chain = nil
        foreach(id ids
          edge = edges[id]
          if(removed[id] then
            when(chain chains = cons(chain chains) chain = nil)
          else
            if(chain then
              chain = append(chain list(nth(4 edge)))
            else
              chain = list(nth(3 edge) nth(4 edge))
            )
          )
        )
        when(chain chains = cons(chain chains))
        when(length(chains) > 1
          error("Sch2PNG: Cannot safely trim a self-intersecting wire in the export copy.\n")
        )
        plans = cons(list(car(record) car(chains)) plans)
      )
    )
    plans
  )
)

procedure(Sch2PNGDistanceToWire(point points)
  let((previous dx dy px py span fraction distance best)
    foreach(finish points
      when(previous
        dx = xCoord(finish) - xCoord(previous)
        dy = yCoord(finish) - yCoord(previous)
        px = xCoord(point) - xCoord(previous)
        py = yCoord(point) - yCoord(previous)
        span = dx*dx + dy*dy
        fraction = if(span > 1e-18 then max(0.0 min(1.0 (px*dx + py*dy) / span)) else 0.0)
        px = px - fraction*dx
        py = py - fraction*dy
        distance = px*px + py*py
        when(best == nil || distance < best best = distance)
      )
      previous = finish
    )
    best
  )
)

procedure(Sch2PNGRemoveDisabledWires(cv seedBoxes)
  let((records points seeds protected boxes figs plans count wire retained oldPoints
        oldDistance newDistance unsafeBoxes)
    foreach(inst cv~>instances boxes = append(Sch2PNGInstancePinBoxes(inst) boxes))
    foreach(term cv~>terminals
      foreach(pin term~>pins
        figs = pin~>figs
        unless(figs when(pin~>fig figs = list(pin~>fig)))
        foreach(fig figs
          if(fig~>objType == "inst" then
            boxes = append(Sch2PNGInstancePinBoxes(fig) boxes)
          else
            when(fig~>bBox boxes = cons(fig~>bBox boxes))
          )
        )
      )
    )
    foreach(fig cv~>shapes
      when(fig~>layerName == "wire" && fig~>purpose == "drawing"
        if(member(fig~>objType list("line" "path")) && length(fig~>points) >= 2 then
          records = cons(list(fig sprintf(nil "%L" fig~>net) fig~>points) records)
          points = append(fig~>points points)
        else
          when(fig~>bBox unsafeBoxes = cons(fig~>bBox unsafeBoxes))
        )
      )
    )
    ; Preserve contacts with unfamiliar wire geometry. Bounding boxes may
    ; retain a little extra wire, but never cut through an unknown connection.
    foreach(record records
      foreach(box unsafeBoxes
        protected = append(Sch2PNGWireBoxContacts(caddr(record) box) protected)
      )
    )
    foreach(box seedBoxes
      seeds = cons(centerBox(box) seeds)
      foreach(point points when(Sch2PNGPointInBox(point box) seeds = cons(point seeds)))
    )
    foreach(box boxes
      protected = cons(centerBox(box) protected)
      foreach(point points when(Sch2PNGPointInBox(point box) protected = cons(point protected)))
    )
    ; Hierarchical pin-layer query also protects schematic I/O pin symbols.
    foreach(point append(points seeds)
      when(dbGetOverlaps(cv list(point point) list("pin" "drawing") 1)
        protected = cons(point protected)
      )
    )
    plans = Sch2PNGPruneWireData(records seeds protected)
    count = 0
    foreach(plan plans
      wire = car(plan)
      retained = cadr(plan)
      when(dbIsId(wire)
        if(retained then
          oldPoints = wire~>points
          figs = wire~>children
          foreach(child figs
            when(dbIsId(child) && child~>objType == "label" &&
                 child~>lpp == list("wire" "label") && child~>xy
              oldDistance = Sch2PNGDistanceToWire(child~>xy oldPoints)
              newDistance = Sch2PNGDistanceToWire(child~>xy retained)
              when(oldDistance != nil && newDistance != nil && oldDistance + 1e-12 < newDistance
                unless(dbDeleteObject(child)
                  error("Sch2PNG: Cannot remove a detached wire label in the export copy.\n")
                )
              )
            )
          )
          wire~>points = retained
        else
          unless(dbDeleteObject(wire)
            error("Sch2PNG: Cannot remove a disabled-instance wire in the export copy.\n")
          )
        )
        count = count + 1
      )
    )
    count
  )
)

; After physical branch cleanup, remove any affected logical nets that have
; no remaining instance or top-level terminal, including their labels.
procedure(Sch2PNGRemoveOrphanNets(cv affected)
  let((orphans count figs)
    orphans = setof(net cv~>nets
      !(net~>instTerms || net~>term) &&
      exists(fig net~>figs affected[fig]))
    count = 0
    foreach(net orphans
      when(dbIsId(net)
        ; Snapshot the figures before deletion. Removing a parent wire may
        ; also delete its attached label, so skip IDs already freed by it.
        figs = net~>figs
        foreach(fig figs
          when(dbIsId(fig)
            unless(dbDeleteObject(fig)
              error("Sch2PNG: Could not remove an orphan wire from the export copy.\n")
            )
          )
        )
        when(dbIsId(net)
          unless(dbDeleteObject(net)
            error("Sch2PNG: Could not remove an orphan net from the export copy.\n")
          )
        )
        count = count + 1
      )
    )
    count
  )
)

procedure(Sch2PNGExportSVGWindow(win path)
  schExportSVG(
    ?windowId        win
    ?path            path
    ?background      "white"
    ?foreground      "black"
    ?color           'hiBiColor
    ?grid            'none
    ?drawBBox        nil
    ?honorVisibility t
  )
)

; A new window on the original view would still share its database. Make a
; genuinely separate temporary cell before deleting anything. Only the copy
; is edited/saved; nets orphaned by removal are cleaned from the copy.
procedure(Sch2PNGExportSnapshot(win cv path labels jobDir)
  let((lib cell view copyCV copyWin copied owned ok count leaf cellObj affected
        removedNets seedBoxes removedWires)
    if(Sch2PNGOptions['ignoreDisabled] &&
       exists(inst cv~>instances Sch2PNGIsDisabled(inst)) then
      lib = cv~>libName
      view = cv~>viewName
      leaf = pcreReplace(pcreCompile(".*/") jobDir "" 1)
      cell = strcat("Sch2PNG_export_"
        pcreReplace(pcreCompile("[^A-Za-z0-9_]") leaf "_" 0))
      when(ddGetObj(lib cell)
        error("Sch2PNG: Temporary cell %s/%s already exists. Retry the export.\n" lib cell)
      )
      unwindProtect(
        progn(
          ; The seventh argument is overwrite=nil. Never replace an existing cell.
          copyCV = dbCopyCellView(cv lib cell view nil nil nil)
          unless(copyCV && copyCV != cv && copyCV~>libName == lib &&
                 copyCV~>cellName == cell && copyCV~>viewName == view
            copyCV = nil
            error("Sch2PNG: Cannot create a separate export copy. The source library must be writable.\n")
          )
          owned = t
          Sch2PNGExtractConnections(copyCV)
          affected = Sch2PNGDisabledNetFigures(copyCV)
          foreach(inst copyCV~>instances
            when(Sch2PNGIsDisabled(inst)
              seedBoxes = append(Sch2PNGInstancePinBoxes(inst) seedBoxes)
            )
          )
          count = 0
          foreach(inst copyCV~>instances
            when(Sch2PNGIsDisabled(inst)
              unless(dbDeleteObject(inst)
                error("Sch2PNG: Could not remove a disabled instance from the export copy.\n")
              )
              count = count + 1
            )
          )
          unless(count > 0 && !exists(inst copyCV~>instances Sch2PNGIsDisabled(inst))
            error("Sch2PNG: Could not verify disabled-instance removal in the export copy.\n")
          )
          removedWires = Sch2PNGRemoveDisabledWires(copyCV seedBoxes)
          Sch2PNGExtractConnections(copyCV)
          removedNets = Sch2PNGRemoveOrphanNets(copyCV affected)
          when(removedNets > 0 Sch2PNGExtractConnections(copyCV))
          when(labels Sch2PNGWriteLabels(copyCV labels))
          unless(dbSave(copyCV)
            error("Sch2PNG: Cannot save the temporary export copy.\n")
          )
          unless(dbClose(copyCV)
            error("Sch2PNG: Cannot close the temporary export copy before displaying it.\n")
          )
          copyCV = nil
          copyWin = hiCreateWindow(list(0:0 800:800) "none" "Sch2PNG Export")
          unless(copyWin error("Sch2PNG: Cannot open a temporary export window.\n"))
          copyWin->neverCurrentWindow = t
          deOpenCellView(lib cell view "schematic" copyWin "r")
          copied = geGetWindowCellView(copyWin)
          unless(copied && copied != cv && copied~>libName == lib &&
                 copied~>cellName == cell && copied~>viewName == view
            error("Sch2PNG: The temporary window did not open the independent export copy.\n")
          )
          when(copied~>bBox hiZoomIn(copyWin copied~>bBox))
          ok = Sch2PNGExportSVGWindow(copyWin path)
          printf("Sch2PNG: Omitted %d instance(s); trimmed/deleted %d wire(s), removed %d orphan net(s).\n"
            count removedWires removedNets)
        )
        progn(
          when(copyWin errset(hiCloseWindow(copyWin) t))
          when(copyCV errset(dbClose(copyCV) t))
          when(owned
            if(exists(openCV dbGetOpenCellViews()
                 openCV~>libName == lib && openCV~>cellName == cell) then
              printf("Sch2PNG: Temporary cell %s/%s is still open; close it before removing it.\n" lib cell)
            else
              cellObj = ddGetObj(lib cell)
              when(cellObj
                unless(car(errset(ddDeleteObj(cellObj) t))
                  printf("Sch2PNG: Could not remove temporary cell %s/%s.\n" lib cell)
                )
              )
            )
          )
        )
      )
    else
      ok = Sch2PNGExportSVGWindow(win path)
      when(labels Sch2PNGWriteLabels(cv labels))
    )
    ok
  )
)

; Use a private snapshot as renderer input. Publish the public raw SVG through
; a separate temporary file on the same filesystem, preserving the last export on failure.
; These commands target the Linux host running Virtuoso; every path is quoted.
procedure(Sch2PNGPublishSVG(source target)
  let((stage status)
    stage = strcat(source ".publish")
    unwindProtect(
      progn(
        status = system(strcat("cp -- " Sch2PNGQuote(source) " " Sch2PNGQuote(stage)
          " && mv -f -- " Sch2PNGQuote(stage) " " Sch2PNGQuote(target)))
        unless(status == 0 && isFile(target)
          error("Sch2PNG: Could not publish source SVG to %s.\n" target)
        )
      )
      Sch2PNGRemoveFile(stage)
    )
    target
  )
)

procedure(Sch2PNGPathPart(value)
  stringp(value) && value != "" && value != "." && value != ".." &&
    !pcreMatchp("[/\\\\[:cntrl:]]" value) && !pcreMatchp("^\\s*$" value)
)

; Accept an optional extension pasted into the filename field. The same stem
; names both the raw SVG and rendered PNG; paths are set in Output folder.
procedure(Sch2PNGOutputStem(value)
  unless(stringp(value) error("Sch2PNG: Expected an output filename string.\n"))
  if(value == "" then
    ""
  else
    let((stem)
      stem = pcreReplace(pcreCompile("(?i)\\.(svg|png)$") value "" 1)
      unless(Sch2PNGPathPart(stem)
        error("Sch2PNG: Use a filename without directory separators or control characters.\n")
      )
      stem
    )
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
  let((cv dir base svg png jobDir privateSVG labels ok cid)
    unless(win error("Sch2PNG: Activate a schematic window first.\n"))
    cv = geGetWindowCellView(win)
    unless(cv && cv~>cellViewType == "schematic"
      error("Sch2PNG: The current window must display a schematic.\n")
    )
    unless(Sch2PNGPathPart(cv~>libName) && Sch2PNGPathPart(cv~>cellName) &&
           Sch2PNGPathPart(cv~>viewName)
      error("Sch2PNG: Invalid library, cell or view name for an output path.\n")
    )
    dir = Sch2PNGGetOutputDir(folder)
    base = Sch2PNGOutputStem(Sch2PNGOutputName)
    if(base == "" then
      base = strcat(cv~>libName "-" cv~>cellName "-" cv~>viewName)
    )
    when(isFile(dir) error("Sch2PNG: Expected a folder, found a file at %s.\n" dir))
    base = strcat(dir "/" base)
    svg = strcat(base ".svg")
    png = strcat(base ".png")
    when(isDir(svg) || isDir(png)
      error("Sch2PNG: An output filename is already a directory. Choose another name.\n")
    )
    when(Sch2PNGBusy[png]
      error("Sch2PNG: An export is already writing %s. Wait or choose Cancel Running Exports.\n" png)
    )
    when(makePNG && !isFile(Sch2PNGScript)
      error("Sch2PNG: Cannot find the renderer %s. Keep both files together.\n" Sch2PNGScript)
    )
    unless(isDir(dir) createDirHier(dir))
    unless(isDir(dir) error("Sch2PNG: Cannot create %s.\n" dir))
    ; Reserve the directory before writing files. A concurrent reservation
    ; cannot overwrite another job; the user can retry if creation fails.
    jobDir = makeTempFileName(strcat(dir "/.Sch2PNG-"))
    unless(createDir(jobDir) error("Sch2PNG: Cannot reserve job directory %s.\n" jobDir))
    privateSVG = strcat(jobDir "/source.svg")
    unwindProtect(
      progn(
        when(makePNG labels = strcat(jobDir "/labels.tsv"))
        ok = Sch2PNGExportSnapshot(win cv privateSVG labels jobDir)
        unless(ok && isFile(privateSVG) && fileLength(privateSVG) > 0
          error("Sch2PNG: SVG export failed for %s.\n" svg)
        )
        Sch2PNGPublishSVG(privateSVG svg)
        printf("Sch2PNG: Exported %s/%s/%s to %s\n"
          cv~>libName cv~>cellName cv~>viewName svg)
        if(makePNG then
          cid = Sch2PNGStart(privateSVG png labels jobDir)
        else
          Sch2PNGMessage(strcat("Saved SVG\n" svg))
        )
      )
      unless(cid
        Sch2PNGRemoveFile(privateSVG)
        Sch2PNGRemoveFile(labels)
        Sch2PNGRemoveJobDir(jobDir)
      )
    )
    if(makePNG then cid else svg)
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
  let((f stemResult)
    f = Sch2PNGConfigForm
    stemResult = errset(Sch2PNGOutputStem(f->outputName->value) t)
    if(f->pixels->value && f->pixels->value > 0 &&
       f->margin->value && f->margin->value >= 0 &&
       f->stroke->value && f->stroke->value > 0 &&
       f->textScale->value && f->textScale->value >= 25 && f->textScale->value <= 400 &&
       pcreMatchp("^#[0-9a-fA-F]{6}$" f->pinColor->value) &&
       pcreMatchp("^#[0-9a-fA-F]{6}$" f->ioLabelColor->value) &&
       pcreMatchp("^#[0-9a-fA-F]{6}$" f->instanceColor->value) &&
       pcreMatchp("^#[0-9a-fA-F]{6}$" f->annotationColor->value) &&
       f->pythonExe->value != "" &&
       stemResult &&
       (f->fontFile->value == "" || isFile(simplifyFilename(f->fontFile->value))) &&
       errset(Sch2PNGSetOutputDir(f->outputFolder->value) t) then
      hiSetCallbackStatus(f t)
      Sch2PNGOptions['pixels] = f->pixels->value
      Sch2PNGOptions['margin] = f->margin->value
      Sch2PNGOptions['stroke] = f->stroke->value
      Sch2PNGOptions['textScale] = f->textScale->value
      Sch2PNGOptions['color] = f->pinColor->value
      Sch2PNGOptions['ioLabelColor] = f->ioLabelColor->value
      Sch2PNGOptions['instanceColor] = f->instanceColor->value
      Sch2PNGOptions['annotationColor] = f->annotationColor->value
      Sch2PNGOptions['annotationBold] = f->annotationBold->value
      Sch2PNGOptions['annotationBackground] = f->annotationBackground->value
      Sch2PNGOptions['optimizeAnnotations] = f->optimizeAnnotations->value
      Sch2PNGOptions['transparentBackground] = f->transparentBackground->value
      Sch2PNGOptions['fractions] = f->fractions->value
      Sch2PNGOptions['showWLUnits] = f->showWLUnits->value
      Sch2PNGOptions['showComponentValues] = f->showComponentValues->value
      Sch2PNGOptions['fingers] = f->fingers->value
      Sch2PNGOptions['multiplier] = f->multiplier->value
      Sch2PNGOptions['hideBody] = f->hideBody->value
      Sch2PNGOptions['showPortsOnNode] = f->showPortsOnNode->value
      Sch2PNGOptions['ignorePowerPort] = f->ignorePowerPort->value
      Sch2PNGOptions['ignoreDisabled] = f->ignoreDisabled->value
      Sch2PNGOptions['instanceNumber] = f->instanceNumber->value
      Sch2PNGOptions['instanceName] = f->instanceName->value
      Sch2PNGOutputName = car(stemResult)
      f->outputName->value = Sch2PNGOutputName
      Sch2PNGFontFile = f->fontFile->value
      Sch2PNGPython = f->pythonExe->value
      printf("Sch2PNG: Settings saved for this session.\n")
      t
    else
      hiSetCallbackStatus(f nil)
      Sch2PNGMessage(strcat("Choose a folder or leave it blank for the project default.\n"
        "Use a base filename without directory separators; blank uses library-cell-view.\n"
        "Check widths, padding, text scale (25-400%), port/name/annotation colours, Python and font file.\n"
        "See the CIW for folder errors.") t)
      nil
    )
  )
)

procedure(Sch2PNGSettings()
  unless(boundp('Sch2PNGConfigForm) && Sch2PNGConfigForm
    Sch2PNGConfigForm = hiCreateAppForm(
      ?name gensym("Sch2PNGConfig")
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
        hiCreateStringField(?name 'outputName ?prompt "Output filename (blank = auto)" ?value "")
        hiCreateIntField(?name 'pixels ?prompt "PNG width (pixels)" ?value 4400)
        hiCreateIntField(?name 'margin ?prompt "Padding (SVG units)" ?value 32)
        hiCreateFloatField(?name 'stroke ?prompt "Line width (SVG units)" ?value 3.5)
        hiCreateFloatField(?name 'textScale ?prompt "Text scale (25-400%)" ?value 100.0)
        hiCreateStringField(?name 'annotationColor ?prompt "W/L, nf, m, R/C colour (#RRGGBB)" ?value "#0072B2")
        hiCreateBooleanButton(?name 'annotationBold ?buttonText "Bold annotations (W/L, nf, m, R/C)" ?value nil)
        hiCreateBooleanButton(?name 'annotationBackground ?buttonText "White W/L background" ?value t)
        hiCreateBooleanButton(?name 'optimizeAnnotations ?buttonText "Optimize annotation placement" ?value t)
        hiCreateBooleanButton(?name 'transparentBackground ?buttonText "Transparent export background" ?value nil)
        hiCreateStringField(?name 'pinColor ?prompt "I/O port colour (#RRGGBB)" ?value "#D55E00")
        hiCreateStringField(?name 'ioLabelColor ?prompt "I/O name colour (#RRGGBB)" ?value "#222222")
        hiCreateStringField(?name 'instanceColor ?prompt "Instance port colour (#RRGGBB)" ?value "#222222")
        hiCreateBooleanButton(?name 'showPortsOnNode ?buttonText "Show ports on the node" ?value nil)
        hiCreateBooleanButton(?name 'ignorePowerPort ?buttonText "Ignore power port" ?value t)
        hiCreateBooleanButton(?name 'fractions ?buttonText "Include W/L" ?value t)
        hiCreateBooleanButton(?name 'showWLUnits ?buttonText "Show W/L units (auto nm/um)" ?value nil)
        hiCreateBooleanButton(?name 'showComponentValues ?buttonText "Show component values (R/C)" ?value nil)
        hiCreateBooleanButton(?name 'fingers ?buttonText "Include finger count (nf)" ?value nil)
        hiCreateBooleanButton(?name 'multiplier ?buttonText "Include total multiplier (m)" ?value nil)
        hiCreateBooleanButton(?name 'hideBody ?buttonText "Hide MOSFET body connections" ?value nil)
        hiCreateBooleanButton(?name 'ignoreDisabled ?buttonText "Ignore disabled instances and attached wires" ?value nil)
        hiCreateBooleanButton(?name 'instanceNumber ?buttonText "Include instance number (M0/I3)" ?value nil)
        hiCreateBooleanButton(?name 'instanceName ?buttonText "Include instance name (cell/model)" ?value nil)
        hiCreateStringField(?name 'fontFile ?prompt "Font file (blank = automatic)" ?value "")
        hiCreateButton(?name 'cancelJobs ?buttonText "Cancel Running Exports"
                       ?callback "Sch2PNGCancel()")
        hiCreateStringField(?name 'pythonExe ?prompt "Python executable" ?value "python3")
      )
    )
  )
  unless(hiIsFormDisplayed(Sch2PNGConfigForm)
    Sch2PNGConfigForm->outputFolder->value = Sch2PNGOutputDir
    Sch2PNGConfigForm->outputName->value = Sch2PNGOutputName
    Sch2PNGConfigForm->fontFile->value = Sch2PNGFontFile
    Sch2PNGConfigForm->instanceNumber->value = Sch2PNGOptions['instanceNumber]
    Sch2PNGConfigForm->instanceName->value = Sch2PNGOptions['instanceName]
    Sch2PNGConfigForm->pixels->value = Sch2PNGOptions['pixels]
    Sch2PNGConfigForm->margin->value = Sch2PNGOptions['margin]
    Sch2PNGConfigForm->stroke->value = Sch2PNGOptions['stroke]
    Sch2PNGConfigForm->textScale->value = Sch2PNGOptions['textScale]
    Sch2PNGConfigForm->annotationColor->value = Sch2PNGOptions['annotationColor]
    Sch2PNGConfigForm->annotationBold->value = Sch2PNGOptions['annotationBold]
    Sch2PNGConfigForm->annotationBackground->value = Sch2PNGOptions['annotationBackground]
    Sch2PNGConfigForm->optimizeAnnotations->value = Sch2PNGOptions['optimizeAnnotations]
    Sch2PNGConfigForm->transparentBackground->value = Sch2PNGOptions['transparentBackground]
    Sch2PNGConfigForm->pinColor->value = Sch2PNGOptions['color]
    Sch2PNGConfigForm->ioLabelColor->value = Sch2PNGOptions['ioLabelColor]
    Sch2PNGConfigForm->instanceColor->value = Sch2PNGOptions['instanceColor]
    Sch2PNGConfigForm->fractions->value = Sch2PNGOptions['fractions]
    Sch2PNGConfigForm->showWLUnits->value = Sch2PNGOptions['showWLUnits]
    Sch2PNGConfigForm->showComponentValues->value = Sch2PNGOptions['showComponentValues]
    Sch2PNGConfigForm->fingers->value = Sch2PNGOptions['fingers]
    Sch2PNGConfigForm->multiplier->value = Sch2PNGOptions['multiplier]
    Sch2PNGConfigForm->hideBody->value = Sch2PNGOptions['hideBody]
    Sch2PNGConfigForm->showPortsOnNode->value = Sch2PNGOptions['showPortsOnNode]
    Sch2PNGConfigForm->ignorePowerPort->value = Sch2PNGOptions['ignorePowerPort]
    Sch2PNGConfigForm->ignoreDisabled->value = Sch2PNGOptions['ignoreDisabled]
    Sch2PNGConfigForm->pythonExe->value = Sch2PNGPython
    hiDisplayForm(Sch2PNGConfigForm)
  )
)

; Let the Design Editor merge our pulldown with the other menu triggers.
procedure(Sch2PNGMenuTrigger(_args)
  unless(boundp('Sch2PNGMainMenu) && Sch2PNGMainMenu
    Sch2PNGMainMenu = hiCreatePulldownMenu(gensym("Sch2PNGMenu") "Sch2PNG"
      list(
        hiCreateMenuItem(?name 'Sch2PNGDoPNG ?itemText "Export PNG"
                         ?callback "Sch2PNG()")
        hiCreateMenuItem(?name 'Sch2PNGChoosePNG ?itemText "Export PNG To..."
                         ?callback "Sch2PNGExportTo()")
        hiCreateMenuItem(?name 'Sch2PNGDoSVG ?itemText "Export SVG Only"
                         ?callback "Sch2PNGExportSVG()")
        hiCreateMenuItem(?name 'Sch2PNGCancelJobs ?itemText "Cancel Running Exports"
                         ?callback "Sch2PNGCancel()")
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
