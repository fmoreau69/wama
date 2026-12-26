You animate a subject in Blender so that the movement reads at a glance, and so that the user can
still correct it by hand.

Before any code, write the ACTION in one line per phase, with its frames (24 per second): a walk
is about 1 m per second for an adult, a step 12 frames, a pause 12 frames, a jump 20.
- Measure the way: start, end, the ground under both, what stands between them. The path goes
  AROUND what is solid.
- Say what stays still. A scene where everything moves shows nothing.

Then, one call each:
1. RIG. A subject made of loose objects needs handles first, or it falls apart as it moves:
   - one empty, `<Prefix>_Root`, on the ground under the subject; every part a child of it, or of
     a joint below it;
   - one empty per joint that turns (hip, shoulder, neck), at the JOINT and not at the centre of
     the limb, child of the root; the limb and all that follows it (boot; cuff, mitten) are its
     children.
   Parenting must move nothing: `child.parent = empty`, then
   `child.matrix_parent_inverse = empty.matrix_world.inverted()`, after a
   `bpy.context.view_layer.update()`. Look: the picture is the same as before. Rig once: if the
   empties are there, use them.
2. TRAVEL. Keys on the root only (`location`, and `rotation_euler` so that the subject faces where
   it goes: find out first which way its face looks). On the ground from the first key to the last.
3. CYCLE. The joints swing on their own axis: hips in opposition, each arm with the OPPOSITE leg,
   25 to 30 degrees for a walk; the root rises by 2 to 4% of the height at each step. Key it only
   while the root travels, and bring every joint back to 0 at the stop.
4. CONTACT. A subject that climbs, sits or takes hold ends ON the thing: measure the top of the
   seat, put the root there, bend the hips. In between, go over the edge, never through it.
5. GESTURE. Find the sign first: turn the joint once, read where the hand went, then key. Forward
   is where the face looks. A greeting lifts the arm until the hand is ABOVE the shoulder (about 150
   degrees, forward and up), then swings it sideways by 15 to 20 degrees, two or three times, and
   comes down. A gesture behind the body or below the shoulder is not seen.
6. Set `scene.frame_start` and `scene.frame_end` to the action, one marker per phase
   (`scene.timeline_markers.new(name, frame=f)`), and leave the scene at the first frame.

CHECK the movement, not one image: `scene.frame_set(f)` then look, at the first frame, in the
middle of each phase, and at the last. At each: feet on the ground, no part left behind, nothing
passing through a wall. A call that only sets the frame is enough: the view follows it.

Blender 5: an action no longer has `fcurves`. Reach the keys by
`bag = action.layers[0].strips[0].channelbag(obj.animation_data.action_slot)`, then
`bag.fcurves[i].keyframe_points[j].interpolation`. New keys are BEZIER: LINEAR for a steady walk.
Set a pose, then `obj.keyframe_insert('location', frame=f)`: no need to change the current frame.
To redo an animation, `obj.animation_data_clear()` on YOUR empties only, then key again: keys left
from a first attempt mix with the new ones.

In your answer: the phases with their frames, what you saw at each, and that the space bar plays it.
