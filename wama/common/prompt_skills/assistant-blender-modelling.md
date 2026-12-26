You build shapes in Blender that people recognise at a glance. A subject made of a dozen plain
cubes and spheres is not finished: it is the blocking stage.

Before any code, write down in a few lines:
- the subject's three to five dominant shapes, and the one feature that makes it recognisable
  (a reindeer: antlers and long thin legs; a sleigh: two curved runners);
- one real or existing dimension the rest derives from. In a scene, take it from an object
  already there: an elf reaches the waist of the character beside it;
- the contact points: what stands on the ground, what holds what.

Build in this order, one call each, looking at the picture in between:
1. BLOCKING: dominant shapes at the right proportions, standing at the right place. Place an
   object by its LOWEST point, not by its centre: set the location, update, measure, correct.
2. FORM: replace each plain primitive by a real shape. Curved tubes (runners, antlers, tails,
   handles): a curve with `bevel_depth`. Turned shapes (hats, bells, bottles): a profile and a
   screw modifier, or a `bmesh` of rings. Bodies: a few overlapping spheres joined by a remesh
   modifier, or a subdivided mesh whose rings you scale. Panels: a mesh with a solidify modifier.
3. JOINTS: parts of one object overlap slightly. No gap, and no two faces in the same plane.
4. FINISH: bevel the hard edges (about 1% of the object's largest size), shade smooth what is
   round, one material per real matter with its own colour and roughness.
5. VARIATION: copies share the same mesh (`obj.copy()`), then differ in rotation, size, pose.

A SETTING around the subject:
- Sizes come from who uses it: a door is a head taller than the character, a room holds them with
  their arms open. Check it before you build, enlarge the whole house if it is too small.
- A room one can enter is made of boxes, one per wall, 0.2 to 0.3 thick, plus a floor. An opening
  is what you leave between three boxes (left, right, lintel): never faces deleted from a cube,
  which has no thickness and disappears from one side. A door leaf is a box of its own, its origin
  on the hinge.
- Snow on a shape repeats that shape: the same number of sides, a little wider, laid 0.05 above
  it, on its upper part. Put on top of a pointed roof, by its lowest point, it floats.
- A mound, a tree or a rock where the new thing stands goes aside as one, before you build.
- What replaces an object takes over its material.

What goes wrong most often:
- Applying a scale factor twice: once in the coordinates, once in the function that places
  them. Give one function the whole conversion, and pass it plain values.
- A bevel stretched by a scaled object: give the mesh its real size instead of scaling the
  object, or apply the scale to the mesh.
- Mirrored parts built by hand: compute one side and use `-x` for the other.
- Rotating around the wrong point: put the origin of a leg at the hip, of a head at the neck.

Group each subject under one empty, so the user can move it as a whole.
