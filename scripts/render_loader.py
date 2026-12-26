"""Generate the original Gifty loading clip offline with Blender + FFmpeg.
Run: blender -b -t 4 -P scripts/render_loader.py -- /tmp/gifty-frames
Then use FFmpeg to encode frames (see docs/experience.md).
"""
import bpy, math, sys
from mathutils import Vector
from pathlib import Path

out = Path(sys.argv[sys.argv.index("--")+1])
out.mkdir(parents=True, exist_ok=True)
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
s=bpy.context.scene
s.render.engine='CYCLES'
s.cycles.samples=56
s.cycles.use_denoising=False
s.cycles.max_bounces=4
s.render.resolution_x=s.render.resolution_y=288
s.render.resolution_percentage=100
s.render.fps=24
s.frame_start=1
s.frame_end=48
s.frame_step=3
s.render.image_settings.file_format='PNG'
s.render.filepath=str(out)+'/frame-'
s.world.color=(.14,.16,.25)
def mat(name,color,metal=0,rough=.3,emit=0):
    m=bpy.data.materials.new(name);m.diffuse_color=(*color,1);m.use_nodes=True
    p=m.node_tree.nodes.get('Principled BSDF')
    p.inputs['Base Color'].default_value=(*color,1)
    p.inputs['Metallic'].default_value=metal
    p.inputs['Roughness'].default_value=rough
    if emit:
        p.inputs['Emission Color' if bpy.app.version >= (4,0,0) else 'Emission'].default_value=(*color,1)
        p.inputs['Emission Strength'].default_value=emit
    return m
navy=mat('Midnight',(.018,.037,.09),.12,.48)
blue=mat('Glacier enamel',(.095,.36,.86),.46,.21)
lid=mat('Ice-blue polished lid',(.31,.66,.98),.46,.23)
silver=mat('Iridescent pearl ribbon',(.70,.84,1),.61,.2)
pink=mat('Rose reflection',(.61,.39,.91),.35,.24)
light=mat('Luminous facets',(.34,.63,1),.15,.25,1.1)
bpy.ops.object.empty_add(location=(0,0,0))
gift=bpy.context.object
def cube(name,loc,dim,m,bevel=.07,parent=gift):
    bpy.ops.mesh.primitive_cube_add(size=1,location=loc)
    o=bpy.context.object;o.name=name;o.dimensions=dim
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    b=o.modifiers.new('Soft precision edges','BEVEL');b.width=bevel;b.segments=5
    o.modifiers.new('Weighted normals','WEIGHTED_NORMAL')
    o.data.materials.append(m)
    if parent:o.parent=parent
    return o
cube('Gift box',(0,0,1.02),(1.75,1.75,1.45),blue,.15)
cube('Floating lid',(0,0,1.79),(1.91,1.91,.34),lid,.12)
for y in (-.884,.884):
    cube('Silk ribbon',(0,y,1.03),(.30,.035,1.40),silver,.017)
for x in (-.884,.884):
    cube('Silk ribbon',(x,0,1.03),(.035,.30,1.40),silver,.017)
for y in (-.964,.964):
    cube('Lid ribbon',(0,y,1.79),(.31,.025,.29),silver,.012)
for x in (-.964,.964):
    cube('Lid ribbon',(x,0,1.79),(.025,.31,.29),silver,.012)
cube('Top ribbon',(0,0,1.963),(.31,1.83,.035),silver,.015)
cube('Cross ribbon',(0,0,1.965),(1.83,.31,.035),silver,.015)
def curve(name,points,depth,m,parent=gift,closed=False):
    c=bpy.data.curves.new(name,'CURVE');c.dimensions='3D';c.resolution_u=18;c.bevel_depth=depth;c.bevel_resolution=4
    sp=c.splines.new('BEZIER');sp.bezier_points.add(len(points)-1)
    for p,co in zip(sp.bezier_points,points):
        p.co=co;p.handle_left_type=p.handle_right_type='AUTO'
    sp.use_cyclic_u=closed
    o=bpy.data.objects.new(name,c);bpy.context.collection.objects.link(o)
    o.data.materials.append(m);o.parent=parent;return o
for sign in (-1,1):
    curve('Sculpted ribbon bow',[(0,0,2.04),(.43*sign,-.04,2.55),(.81*sign,.03,2.43),(.58*sign,.18,2.14),(0,.05,2.04)],.103,silver,closed=True)
    curve('Ribbon tail',[(0,0,2.05),(.37*sign,-.28,2.02),(.69*sign,-.52,2.00),(.87*sign,-.70,1.87)],.072,silver)
cube('Bow knot',(0,0,2.12),(.33,.25,.23),pink,.10)
# Independent faceted accents, moving lightly around the gift.
facets=[]
for i,(x,y,z,r) in enumerate([(-1.40,-.24,1.75,.095),(1.35,.17,2.03,.12),(1.32,-.71,.72,.068),(-.92,.82,2.48,.065),(.15,-1.3,2.7,.045)]):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1,radius=r,location=(x,y,z))
    o=bpy.context.object;o.scale=(.65,.65,1.45);o.data.materials.append(light if i%2==0 else silver);facets.append((o,x,y,z,i))
cube('Stage',(0,0,-.22),(200,200,.32),navy,.01,None)
def area(name,loc,power,color,size):
    bpy.ops.object.light_add(type='AREA',location=loc);o=bpy.context.object;o.name=name;o.data.energy=power;o.data.color=color;o.data.shape='DISK';o.data.size=size
    o.rotation_euler=(Vector((0,0,1))-o.location).to_track_quat('-Z','Y').to_euler()
area('Key softbox',(3,-4,6),820,(.72,.86,1),5)
area('Violet rim',(-4,1,4),950,(.6,.47,1),4)
area('Blue edge',(0,4,5),1000,(.39,.68,1),3)
area('Front fill',(-1,-5,2),190,(1,.82,.92),3)
bpy.ops.object.camera_add(location=(4.8,-7,4.5))
cam=bpy.context.object;cam.rotation_euler=(Vector((0,0,1.37))-cam.location).to_track_quat('-Z','Y').to_euler();cam.data.type='ORTHO';cam.data.ortho_scale=4.8;s.camera=cam
for frame in range(1,49):
    t=math.tau*(frame-1)/48
    gift.location.z=.06+.10*math.sin(t);gift.rotation_euler=(.025*math.sin(t),.035*math.cos(t),.28+.14*math.sin(t+.3))
    gift.keyframe_insert('location',frame=frame);gift.keyframe_insert('rotation_euler',frame=frame)
    for o,x,y,z,i in facets:
        o.location=(x+.07*math.cos(t+i),y+.06*math.sin(t+i),z+.13*math.sin(t+i))
        o.rotation_euler=(t*.5+i,t+i,0)
        o.keyframe_insert('location',frame=frame);o.keyframe_insert('rotation_euler',frame=frame)
s.frame_set(1)
bpy.ops.render.render(animation=True)
