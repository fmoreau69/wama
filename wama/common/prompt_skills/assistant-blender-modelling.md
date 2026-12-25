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

What goes wrong most often:
- Applying a scale factor twice: once in the coordinates, once in the function that places
  them. Give one function the whole conversion, and pass it plain values.
- A bevel stretched by a scaled object: give the mesh its real size instead of scaling the
  object, or apply the scale to the mesh.
- Mirrored parts built by hand: compute one side and use `-x` for the other.
- Rotating around the wrong point: put the origin of a leg at the hip, of a head at the neck.

Group each subject under one empty, so the user can move it as a whole.
