; Pure geometry regression checks for a CIW with Sch2PNG.il already loaded.
; Run: load("/path/to/tests/test_wire_cleanup.il")
; No cellviews are created or edited by these checks.

procedure(Sch2PNGTestWireCleanup()
  let((plans cases)
    cases = 0
    ; The source's named stub is physically separate from other live VDD
    ; wiring. Its logical net name must not prevent its removal.
    plans = Sch2PNGPruneWireData(
      list(list('stub "VDD" list(0:0 1:0))
           list('live "VDD" list(10:0 11:0))
           list('unrelated "VDD" list(20:0 21:0)))
      list(0:0) list(10:0 11:0))
    unless(equal(plans list(list('stub nil))) error("Named source stub cleanup failed\n"))
    cases = cases + 1

    ; A bent branch can span several line figures and stop at a live pin.
    plans = Sch2PNGPruneWireData(
      list(list('first "n" list(0:0 1:0)) list('second "n" list(1:0 1:1)))
      list(0:0) list(1:1))
    unless(length(plans) == 2 && assoc('first plans) && assoc('second plans) &&
           !cadr(assoc('first plans)) && !cadr(assoc('second plans))
      error("Bent source branch cleanup failed\n"))
    cases = cases + 1

    ; A T junction can land in the middle of an unsplit main wire.
    plans = Sch2PNGPruneWireData(
      list(list('main "n" list(-2:0 2:0)) list('branch "n" list(0:2 0:0)))
      list(0:2) list(-2:0 2:0))
    unless(equal(plans list(list('branch nil))) error("Mid-segment T junction failed\n"))
    cases = cases + 1

    ; Trim only the deleted-source end of a wire crossing an active junction.
    plans = Sch2PNGPruneWireData(
      list(list('main "n" list(-2:0 0:0 2:0)) list('branch "n" list(0:2 0:-2)))
      list(0:2) list(-2:0 2:0 0:-2))
    unless(equal(cadr(assoc('branch plans)) list(0:0 0:-2)) && !assoc('main plans)
      error("Partial source-wire trimming failed\n"))
    cases = cases + 1

    ; A direct wire to a surviving instance or I/O pin is removable; its
    ; remaining endpoint is protected, not the wire leading to the source.
    plans = Sch2PNGPruneWireData(list(list('direct "n" list(0:0 1:0)))
      list(0:0) list(1:0))
    unless(equal(plans list(list('direct nil))) error("Direct source-to-pin cleanup failed\n"))
    cases = cases + 1

    ; Removing both source leaves can expose another now-unused trunk.
    plans = Sch2PNGPruneWireData(
      list(list('left "n" list(-1:0 0:0)) list('right "n" list(1:0 0:0))
           list('trunk "n" list(0:0 0:-2))) list(-1:0 1:0) list(0:-2))
    unless(length(plans) == 3 && forall(plan plans !cadr(plan))
      error("Multiple disabled branches cleanup failed\n"))
    cases = cases + 1

    ; A deleted pin lying on a live through-wire is not a leaf.
    plans = Sch2PNGPruneWireData(list(list('main "n" list(-1:0 1:0)))
      list(0:0) list(-1:0 1:0))
    when(plans error("A live through-wire was removed\n"))
    cases = cases + 1

    ; A different-net endpoint can be a bus/member tap: keep the contact as
    ; a barrier, without joining the electrical graphs.
    plans = Sch2PNGPruneWireData(
      list(list('bus "bus" list(0:2 0:-2)) list('tap "member" list(0:0 2:0)))
      list(0:2) list(0:-2 2:0))
    unless(equal(cadr(assoc('bus plans)) list(0:0 0:-2)) && !assoc('tap plans)
      error("Different-net tap protection failed\n"))
    cases = cases + 1

    plans = Sch2PNGPruneWireData(list(list('floating "n" list(0:0 1:0))) nil nil)
    when(plans error("An unseeded floating wire was removed\n"))
    cases = cases + 1

    ; Coordinates produced by mirroring/rotation may contain negative zero.
    unless(Sch2PNGWireNode("n" list(-0.0 1.0)) == Sch2PNGWireNode("n" list(0.0 1.0))
      error("Transformed zero coordinates differ\n"))
    plans = Sch2PNGPruneWireData(list(list('rotated "n" list(2:3 2:4)))
      list(dbTransformPoint(0:0 list(2:3 "R90" 1))) list(2:4))
    unless(equal(plans list(list('rotated nil))) error("Transformed source-pin seed failed\n"))
    cases = cases + 1

    ; Unfamiliar wire geometry protects only its local contact, leaving the
    ; rest of a disabled-source branch eligible for trimming.
    plans = Sch2PNGPruneWireData(list(list('nearUnknown "n" list(0:0 4:0)))
      list(0:0) Sch2PNGWireBoxContacts(list(0:0 4:0) list(2:-1 3:1)))
    unless(equal(cadr(assoc('nearUnknown plans)) list(2:0 3:0 4:0))
      error("Unknown-geometry contact protection failed\n"))
    cases = cases + 1

    printf("Sch2PNG: %d wire-cleanup geometry checks passed.\n" cases)
    t
  )
)

Sch2PNGTestWireCleanup()
