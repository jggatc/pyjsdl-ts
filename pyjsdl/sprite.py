"""
**Sprite module**

The module provides sprite object functionality.
"""

from pyjsdl.rect import rectPool
from pyjsdl import mask
from pyjsdl.util import Dict
from pyjsdl.pylib import int
import pyjsdl


# __pragma__ ('noopov')


def id(obj):
    return obj._identity


class Sprite:
    """
    Sprite object.
    """

    _identity = 0

    def __init__(self, *groups):
        """
        Initialize Sprite object.

        Optional argument inludes group(s) to place sprite.
        Sprite require image and rect attributes for some functionality.
        """
        self._identity = Sprite._identity
        Sprite._identity += 1
        self._groups = dict()
        if len(groups) > 0:
            self.add(*groups)

    def __str__(self):
        s = '<{}(in {} groups)>'
        return s.format(self.__class__.__name__, len(self._groups))

    def __repr__(self):
        return self.__str__()

    def add(self, *groups):
        """
        Add sprite to group(s).
        """
        for group in groups:
            if hasattr(group, '_sprites'):
                group.add(self)
            else:
                self.add(*group)
        return None

    def remove(self, *groups):
        """
        Remove sprite from group(s).
        """
        for group in groups:
            if hasattr(group, '_sprites'):
                group.remove(self)
            else:
                self.remove(*group)
        return None

    def kill(self):
        """
        Remove sprite from all member groups.
        """
        for group in self._groups.values():
            group.remove(self)
        return None

    def alive(self):
        """
        Return True if sprite is member of any groups.
        """
        if len(self._groups) > 0:
            return True
        else:
            return False

    def groups(self):
        """
        Return list of groups that sprite is a member.
        """
        return self._groups.values()

    def update(self, *args):
        """
        Sprite update.

        Method to place sprite update statements that is called by group update.
        """
        pass

    def js_update(self, *args):
        self.update(*args)

    def toString(self):
        return self.__str__()


class Group:
    """
    Group object.
    """

    _identity = 0

    def __init__(self, *sprites):
        """
        Initialize Group object.

        Can optionally be called with sprite(s) to add.
        """
        self._identity = Group._identity
        Group._identity += 1
        self._sprites = dict()
        if len(sprites) > 0:
            self.add(*sprites)
        self._clear_active = False
        self._sprites_drawn = dict()

    def __str__(self):
        s = '<{}({} sprites)>'
        return s.format(self.__class__.__name__, len(self._sprites))

    def __repr__(self):
        return self.__str__()

    def __iter__(self):
        for sprite in self._sprites.values():
            yield sprite

    def __getitem__(self, index):
        #opov pragma disrupts __iter__ call, uses suboptimal __getitem__/__len__
        return self._sprites.values()[index]

    def __contains__(self, sprite):
        return str(id(sprite)) in self._sprites

    def __len__(self):
        return len(self._sprites)

    def sprites(self):
        """
        Return list of sprites in the group.
        """
        return self._sprites.values()

    def copy(self):
        """
        Return copy of group.
        """
        newgroup = self.__class__()
        newgroup._sprites = self._sprites.copy()
        return newgroup

    def add(self, *sprites):
        """
        Add sprite(s) to group.
        """
        for sprite in sprites:
            if hasattr(sprite, '_groups'):
                spriteID = id(sprite)
                if str(spriteID) not in self._sprites:
                    self._sprites[spriteID] = sprite
                    sprite._groups[id(self)] = self
            else:
                self.add(*sprite)
        return None

    def remove(self, *sprites):
        """
        Remove sprite(s) from group.
        """
        for sprite in sprites:
            if hasattr(sprite, '_groups'):
                spriteID = id(sprite)
                if str(spriteID) in self._sprites:
                    self._sprites.pop(spriteID)
                    sprite._groups.pop(id(self))
            else:
                self.remove(*sprite)
        return None

    def has(self, *sprites):
        """
        Check if all sprite(s) in group.
        """
        for sprite in sprites:
            if hasattr(sprite, '_groups'):
                if str(id(sprite)) not in self._sprites:
                    return False
            else:
                if not self.has(*sprite):
                    return False
        return True

    def draw(self, surface):
        """
        Draw sprite on surface.
        """
        surface._blits([(sprite.image,sprite.rect) for sprite in self])
        if self._clear_active:
            rectPool.extend(self._sprites_drawn.values())
            self._sprites_drawn.clear()
            for sprite in self._sprites.keys():
                self._sprites_drawn[sprite] = rectPool.copy(
                                 self._sprites[sprite].rect)
        return None

    def clear(self, surface, background):
        """
        Clear previous sprite drawn to surface

        Uses the background surface to clear.
        The background argument can be a callback function.
        """
        self._clear_active = True
        if background.width:
            surface._blit_clear(background, self._sprites_drawn.values())
        else:
            for sprite in self._sprites_drawn.keys():
                background(surface, self._sprites_drawn[sprite])

    def empty(self):
        """
        Empty group.
        """
        for sprite in self._sprites.values():
            sprite._groups.pop(id(self))
        self._sprites.clear()
        return None

    def update(self, *args):
        """
        Group update.

        Update sprites in group by calling sprite.update.
        """
        for sprite in self._sprites.values():
            sprite.update(*args)
        return None

    def js_update(self, *args):
        self.update(*args)

    def toString(self):
        return self.__str__()


class GroupSingle(Group):
    """
    GroupSingle object.
    """

    def __init__(self, sprite=None):
        """
        Initialize GroupSingle object.

        Group subclass that holds a single sprite.
        Can optionally be called with sprite to add.
        """
        if sprite:
            Group.__init__(self, sprite)
        else:
            Group.__init__(self)

    def add(self, sprite):
        """
        Add sprite to group.

        Addition replaces existing sprite.
        """
        self.empty()
        self._sprites[id(sprite)] = sprite
        sprite._groups[id(self)] = self
        return None

    @property
    def sprite(self):
        return self._sprites.values()[0] if len(self._sprites) > 0 else None

    @sprite.setter
    def sprite(self, sprite):
        self.add(sprite)

    @sprite.deleter
    def sprite(self):
        raise TypeError('Cannot delete the sprite attribute')


class RenderUpdates(Group):
    """
    RenderUpdates object.
    """

    def __init__(self, *sprites):
        """
        Initialize RenderUpdates object.

        Group subsclass that provides dirty draw functions.
        Can optionally be called with sprite(s) to add.
        """
        Group.__init__(self, *sprites)
        self.changed_areas = []

    def draw(self, surface):
        """
        Draw sprite on surface.

        Returns list of Rect of sprites updated, which can be passed to display.update.
        """
        surface._blits([(sprite.image,sprite.rect) for sprite in self])
        if self._clear_active:
            rectPool.extend(self.changed_areas)
            self.changed_areas[:] = []
            for sprite in self._sprites.keys():
                if sprite in self._sprites_drawn:
                    if self._sprites_drawn[sprite].intersects(
                                   self._sprites[sprite].rect):
                        self._sprites_drawn[sprite].union_ip(
                                  self._sprites[sprite].rect)
                    else:
                        self.changed_areas.append(
                            rectPool.copy(self._sprites[sprite].rect))
                else:
                    self.changed_areas.append(
                        rectPool.copy(self._sprites[sprite].rect))
            self.changed_areas.extend(self._sprites_drawn.values())
            self._sprites_drawn.clear()
            for sprite in self._sprites.keys():
                self._sprites_drawn[sprite] = rectPool.copy(
                                 self._sprites[sprite].rect)
        else:
            rectPool.extend(self.changed_areas)
            self.changed_areas[:] = []
            for sprite in self._sprites.values():
                self.changed_areas.append(rectPool.copy(sprite.rect))
        return self.changed_areas


class OrderedUpdates(RenderUpdates):
    """
    OrderUpdates object.
    """

    def __init__(self, *sprites):
        """
        Initialize OrderedUpdates object.

        RenderUpdates subclass that maintains order of sprites.
        Can optionally be called with sprite(s) to add.
        """
        self._orderedsprites = []
        RenderUpdates.__init__(self, *sprites)

    def __iter__(self):
        for sprite in self._orderedsprites:
            yield sprite

    def sprites(self):
        """
        Return ordered list of sprites in the group.
        """
        return self._orderedsprites[:]

    def copy(self):
        """
        Return copy of group.
        """
        newgroup = RenderUpdates.copy(self)
        newgroup._orderedsprites = self._orderedsprites[:]
        return newgroup

    def add(self, *sprites):
        """
        Add sprite(s) to group.

        Maintains order of sprite addition.
        """
        for sprite in sprites:
            if hasattr(sprite, '_groups'):
                spriteID = id(sprite)
                if str(spriteID) not in self._sprites:
                    self._sprites[spriteID] = sprite
                    sprite._groups[id(self)] = self
                    self._orderedsprites.append(sprite)
            else:
                self.add(*sprite)
        return None

    def remove(self, *sprites):
        """
        Remove sprite(s) from group.
        """
        for sprite in sprites:
            if hasattr(sprite, '_groups'):
                spriteID = id(sprite)
                if str(spriteID) in self._sprites:
                    self._sprites.pop(spriteID)
                    sprite._groups.pop(id(self))
                    self._orderedsprites.remove(sprite)
            else:
                self.remove(*sprite)
        return None

    def empty(self):
        """
        Empty group.
        """
        self._orderedsprites[:] = []
        RenderUpdates.empty(self)


class LayeredUpdates(OrderedUpdates):
    """
    LayeredUpdates object.
    """

    # __pragma__ ('kwargs')

    def __init__(self, *sprites, **kwargs):
        """
        Initialize LayeredUpdates object.

        Optional argument sprites to add to group.
        If sprite has a _layer attribute, it will be added to that layer,
        otherwise it will be added to the default layer.
        If provided a default_layer keyword argument, this will be used
        as default, otherwise default_layer will be 0.
        If provided a layer keyword argument, then sprites will be
        added to that layer regardless of the sprite _layer attribute.
        """
        self._layer = {}
        self._layers = []
        if 'default_layer' not in kwargs:
            self._default_layer = 0
        else:
            self._default_layer = kwargs['default_layer']
        if 'layer' not in kwargs:
            self._override_layer = None
        else:
            self._override_layer = kwargs['layer']
        OrderedUpdates.__init__(self, *sprites)

    # __pragma__ ('nokwargs')

    def copy(self):
        """
        Return copy of group.
        """
        newgroup = OrderedUpdates.copy(self)
        for layer in self._layer:
            layer_data = {}
            layer_data['sprite'] = set()
            for spriteID in self._layer[layer]['sprite']:
                layer_data['sprite'].add(spriteID)
            layer_data['index'] = self._layer[layer]['index'][:]
            newgroup._layer[layer] = layer_data
        newgroup._layers = self._layers[:]
        newgroup._default_layer = self._default_layer
        return newgroup

    # __pragma__ ('kwargs')

    def add(self, *sprites, **kwargs):
        """
        Add sprite(s) to group.

        Add sprites with maintaining order based on layer of sprite,
        derived from sprite _layer attribute or if absent default layer.
        If layer keyword argument is provided it is used.
        """
        if 'layer' in kwargs:
            self._override_layer = kwargs['layer']
        for sprite in sprites:
            if hasattr(sprite, '_groups'):
                spriteID = id(sprite)
                if str(spriteID) not in self._sprites:
                    self._sprites[spriteID] = sprite
                    sprite._groups[id(self)] = self
                    if self._override_layer is not None:
                        layer = self._override_layer
                    elif hasattr(sprite, '_layer'):
                        layer = sprite._layer
                    else:
                        layer = self._default_layer
                    if str(layer) not in self._layer:
                        self._add_layer(layer)
                    self._layer[layer]['sprite'].add(spriteID)
                    i = self._layer[layer]['index'][1]
                    self._orderedsprites.insert(i, sprite)
                    self._layer[layer]['index'][1] += 1
                    index = self._layers.index(layer)
                    while index < len(self._layers) - 1:
                        index += 1
                        _layer = self._layers[index]
                        self._layer[_layer]['index'][0] += 1
                        self._layer[_layer]['index'][1] += 1
            else:
                if self._override_layer is not None:
                    kwargs['layer'] = self._override_layer
                self.add(*sprite, **kwargs)
        self._override_layer = None
        return None

    # __pragma__ ('nokwargs')

    def _add_layer(self, layer):
        self._layers.append(layer)
        self._layers.sort()
        index = self._layers.index(layer)
        if index > 0:
            _layer = self._layers[index-1]
            i = self._layer[_layer]['index'][1]
        else:
            i = 0
        self._layer[layer] = {'sprite':set(), 'index':[i,i]}

    def remove(self, *sprites):
        """
        Remove sprite(s) from group.
        """
        for sprite in sprites:
            if hasattr(sprite, '_groups'):
                spriteID = id(sprite)
                if str(spriteID) in self._sprites:
                    self._sprites.pop(spriteID)
                    sprite._groups.pop(id(self))
                    for layer in self._layers:
                        if spriteID in self._layer[layer]['sprite']:
                            break
                    self._layer[layer]['sprite'].remove(spriteID)
                    self._layer[layer]['index'][1] -= 1
                    index = self._layers.index(layer)
                    while index < len(self._layers) - 1:
                        index += 1
                        _layer = self._layers[index]
                        self._layer[_layer]['index'][0] -= 1
                        self._layer[_layer]['index'][1] -= 1
                    if (self._layer[layer]['index'][0]
                            == self._layer[layer]['index'][1]):
                        self._layer.pop(layer)
                        self._layers.remove(layer)
                    self._orderedsprites.remove(sprite)
            else:
                self.remove(*sprite)
        return None

    def empty(self):
        """
        Empty group.
        """
        self._layers[:] = []
        self._layer.clear()
        OrderedUpdates.empty(self)

    def get_sprites_at(self, position):
        """
        Return sprites at position.
        """
        colliding_sprites = []
        for sprite in self._orderedsprites:
            if sprite.rect.collidepoint(position):
                colliding_sprites.append(sprite)
        return colliding_sprites

    def get_sprite(self, index):
        """
        Return sprite at sprites index.
        """
        return self._orderedsprites[index]

    def remove_sprites_of_layer(self, layer):
        """
        Return sprites removed from layer.
        """
        i,j = self._layer[layer]['index']
        sprites = self._orderedsprites[i:j]
        for sprite in sprites:
            self.remove(sprite)
        return sprites

    def layers(self):
        """
        Return list of group layers.
        """
        return self._layers[:]

    def change_layer(self, sprite, new_layer):
        """
        Move sprite to new layer.
        """
        self.remove(sprite)
        self.add(sprite, layer=new_layer)
        return None

    def get_layer_of_sprite(self, sprite):
        """
        Return layer of sprite.
        """
        for layer in self._layers:
            if id(sprite) in self._layer[layer]['sprite']:
                return layer

    def get_top_layer(self):
        """
        Return top layer of group.
        """
        top = len(self._layers)-1
        return self._layers[top]

    def get_bottom_layer(self):
        """
        Return bottom layer of group.
        """
        return self._layers[0]

    def move_to_front(self, sprite):
        """
        Move sprite to top layer.
        """
        self.remove(sprite)
        top = len(self._layers)-1
        self.add(sprite, layer=self._layers[top])
        return None

    def move_to_back(self, sprite):
        """
        Move sprite to layer under bottom layer.
        """
        new_layer = self._layers[0]-1
        self.remove(sprite)
        self.add(sprite, layer=new_layer)
        return None

    def get_top_sprite(self):
        """
        Return sprite at top.
        """
        top = len(self._orderedsprites)-1
        return self._orderedsprites[top]

    def get_sprites_from_layer(self, layer):
        """
        Return sprites on layer.
        """
        i,j = self._layer[layer]['index']
        return self._orderedsprites[i:j]

    def switch_layer(self, layer1, layer2):
        """
        Move sprites to new layer.
        """
        sprites1 = self.remove_sprites_of_layer(layer1)
        sprites2 = self.remove_sprites_of_layer(layer2)
        self.add(sprites1, layer=layer2)
        self.add(sprites2, layer=layer1)


class SceneRender:
    """
    SceneRender object.

    A master group that takes sprites, sprite groups (OrderedUpdates,
    LayeredUpdates, ...), non-sprite objects, and lists of objects.

    Children are drawn in layer order: an explicit layer set via
    change_layer, else the child's own _layer attribute (an integer),
    else attachment order. Each child group draws its own sprites in
    its own order.

    Optional arguments:
        screen -- display surface used by draw() when no surface is given
        background -- surface blitted first each draw (webgl persistence)
        persist -- True re-renders every draw; False only when dirty
        auto -- True registers the scene as the per-frame callback (JS)
    """

    def __init__(self, screen=None, background=None, persist=True,
                 auto=False):
        self.screen = screen
        self.background = background
        self.persist = persist
        self.auto = auto
        self._update_fn = None
        self._children = []
        self._layers = []
        self._ordered = None    # cached layer order; None = recompute
        self._dirty = True
        if auto:
            self.set_auto()

    def __str__(self):
        s = '<SceneRender({} children)>'
        return s.format(len(self._children))

    def __repr__(self):
        return self.__str__()

    def __iter__(self):
        return iter(self._children)

    def __getitem__(self, index):
        return self._children[index]

    def __len__(self):
        return len(self._children)

    def __contains__(self, child):
        return self._index_of(child) >= 0

    def __bool__(self):
        return len(self._children) > 0

    @property
    def dirty(self):
        """
        Dirty flag used by persist=False mode.

        Set True to force the next draw to re-render (e.g. after moving
        a sprite's rect directly). add/remove/change_layer set it
        automatically.
        """
        return self._dirty

    @dirty.setter
    def dirty(self, value):
        self._dirty = value

    def _index_of(self, child):
        for i, c in enumerate(self._children):
            if c is child:
                return i
        return -1

    def _flatten(self, items):
        out = []
        for item in items:
            if isinstance(item, list) or isinstance(item, tuple):
                out.extend(self._flatten(item))
            else:
                out.append(item)
        return out

    def _layer_of(self, child):
        return self._layer_of_index(self._index_of(child))

    def _layer_of_index(self, i):
        """
        Layer value of the child at index i.

        Index-based variant of _layer_of used by draw()'s sort so the
        key lookup is O(1) instead of re-scanning _children per
        comparison.
        """
        if i < 0:
            return 0
        if self._layers[i] is not None:
            return self._layers[i]
        child = self._children[i]
        if hasattr(child, '_layer') and child._layer is not None:
            return child._layer
        return i

    def _invalidate(self):
        """
        Mark the scene dirty and drop the cached draw order.

        Called by every structural mutation (add/remove/empty/
        change_layer). The draw order is cached so per-frame draw() is
        O(n); it is recomputed on the next draw after a mutation.
        """
        self._dirty = True
        self._ordered = None

    # __pragma__ ('kwargs')

    def add(self, *children, layer=None):
        """
        Add child(ren) to the scene.

        Accepts sprites, sprite groups, non-sprite objects, and lists
        of any of these. Lists are flattened; groups are added as a
        single child.

        If layer is given, it is used as the draw layer for every child
        added by this call (as in LayeredUpdates.add); otherwise the
        child's own _layer attribute (an integer) or attachment order is
        used.
        """
        for child in self._flatten(children):
            if self._index_of(child) < 0:
                self._children.append(child)
                self._layers.append(layer)
        self._invalidate()
        return None

    # __pragma__ ('nokwargs')

    def remove(self, *children):
        """
        Remove child(ren) from the scene.
        """
        for child in self._flatten(children):
            i = self._index_of(child)
            if i >= 0:
                self._children.pop(i)
                self._layers.pop(i)
        self._invalidate()
        return None

    # __pragma__ ('kwargs')

    def has(self, *children, deep=False):
        """
        Check if all child(ren) are in the scene.

        By default a child is in the scene only if it is a direct child
        (a group added as a single child is itself in the scene, but
        its sprites are not). With deep=True, membership delegates to
        each child's own has() method, so a sprite inside a child group
        counts as in the scene. deep uses each child's native
        membership, so it costs roughly one group query per child.
        """
        for child in self._flatten(children):
            if self._index_of(child) < 0:
                if not deep or not self._has_deep(child):
                    return False
        return True

    # __pragma__ ('nokwargs')

    def _has_deep(self, child):
        """
        True if child is a direct child or reported by any child's
        has() method.
        """
        if self._index_of(child) >= 0:
            return True
        for container in self._children:
            if hasattr(container, 'has'):
                if container.has(child):
                    return True
        return False

    def sprites(self):
        """
        Return list of children in the scene.
        """
        return list(self._children)

    def empty(self):
        """
        Empty the scene.
        """
        self._children[:] = []
        self._layers[:] = []
        self._invalidate()
        return None

    def change_layer(self, child, layer):
        """
        Set the draw layer of a child.
        """
        i = self._index_of(child)
        if i >= 0:
            self._layers[i] = layer
            self._invalidate()
        return None

    def update(self, *args):
        """
        Update children by calling their update method.

        Recurses into child groups and lists. Objects without an update
        method are skipped.
        """
        for child in self._children:
            self._update_child(child, *args)
        return None

    def js_update(self, *args):
        self.update(*args)

    def _update_child(self, child, *args):
        if isinstance(child, list) or isinstance(child, tuple):
            for c in child:
                self._update_child(c, *args)
        elif hasattr(child, 'update'):
            child.update(*args)

    def draw(self, surface=None):
        """
        Draw the scene on surface.

        Re-blits the background (if set) then every child in layer
        order. Returns list of Rect updated, for display.update.

        A child is drawn by its draw(surface) method if it has one
        (sprite groups, drawable objects), else by blitting its image
        at its rect if it has both (sprites, sprite-like objects).
        A drawable's draw method should return a Rect or list of Rects.
        """
        if surface is None:
            surface = self.screen
        if surface is None:
            return []
        if not self.persist and not self._dirty:
            return []
        rects = []
        if self.background is not None:
            rects.append(surface.blit(self.background, (0, 0)))
        if self._ordered is None:
            # O(n log n) recompute, cached until the scene structure
            # changes. Sort (index, child) pairs by layer, using the
            # index directly (the old key=self._layer_of re-scanned
            # _children per comparison, O(n^2 log n)). Build the pairs
            # as a list first: Transcrypt's sorted() calls .sort() on
            # its argument, and enumerate() yields an iterator, not an
            # array.
            pairs = [(i, self._children[i])
                     for i in range(len(self._children))]
            self._ordered = [p[1] for p in sorted(
                pairs, key=lambda p: self._layer_of_index(p[0]))]
        for child in self._ordered:
            rects.extend(self._draw_child(surface, child))
        self._dirty = False
        return rects

    def render(self, surface=None):
        """
        Alias for draw.
        """
        return self.draw(surface)

    def _draw_child(self, surface, child):
        if isinstance(child, list) or isinstance(child, tuple):
            rects = []
            for c in child:
                rects.extend(self._draw_child(surface, c))
            return rects
        if hasattr(child, 'draw'):
            return self._rects_of(child.draw(surface))
        if hasattr(child, 'image') and hasattr(child, 'rect'):
            return [surface.blit(child.image, child.rect)]
        return []

    def _rects_of(self, result):
        if result is None:
            return []
        if isinstance(result, list) or isinstance(result, tuple):
            return list(result)
        return [result]

    def clear(self, surface, background=None):
        """
        No-op under the webgl scene model.

        The display stage is cleared each frame and draw() re-blits the
        background first, so no explicit clear is needed. Kept for
        Group API parity.
        """
        return None

    def frame(self):
        """
        Run one frame: the update function (if any) then draw.

        Used by auto mode as the per-frame callback.
        """
        if self._update_fn is not None:
            self._update_fn()
        return self.draw()

    def set_auto(self, update_fn=None):
        """
        Register the scene as the per-frame callback (JS engines).

        Each frame the engine calls frame(): update_fn() then draw().
        On PC (no set_callback) the update_fn is stored and the app
        calls frame() each frame instead.
        """
        self._update_fn = update_fn
        if hasattr(pyjsdl, 'set_callback'):
            pyjsdl.set_callback(self.frame)
        return None


def spritecollide(sprite, group, dokill, collided=None):
    """
    Sprite collision function.

    Return list of sprites in group that intersect with sprite.
    The dokill argument is a bool, True removes sprites that collide from all groups.
    An optional collided is a callback function taking two sprites and return bool collision.
    """
    collide = []
    collision = False
    rect1 = sprite.rect
    for _sprite in group:
        rect2 = _sprite.rect
        if (rect1._x < (rect2._x + rect2._width) and
            rect2._x < (rect1._x + rect1._width) and
            rect1._y < (rect2._y + rect2._height) and
            rect2._y < (rect1._y + rect1._height)):
            if collided:
                if not collided(sprite,_sprite):
                    continue
            collide.append(_sprite)
            collision = True
    if collision and dokill:
        for _sprite in collide:
            _sprite.kill()
    return collide


def collide_rect(sprite1, sprite2):
    """
    Sprite collision function.

    Check if the rects of the two sprites intersect.
    Can be used as spritecollide callback function.
    """
    rect1 = sprite1.rect
    rect2 = sprite2.rect
    return (rect1._x < (rect2._x + rect2._width) and
            rect2._x < (rect1._x + rect1._width) and
            rect1._y < (rect2._y + rect2._height) and
            rect2._y < (rect1._y + rect1._height))


def collide_rect_ratio(ratio):
    """
    Sprite collision function.

    Return a callable that checks if the rects of the two sprites intersect.
    The ratio attribute will determine scaling of the rect, where 1.0 is same size.
    Can be used as spritecollide callback function.
    """
    obj = _collide_rect_ratio(ratio)
    return lambda sprite1,sprite2: obj.__call__(sprite1,sprite2)


class _collide_rect_ratio:

    __slots__ = ['ratio']

    def __init__(self, ratio):
        self.ratio = ratio

    def __call__(self, sprite1, sprite2):
        r = sprite1.rect
        x = (r.width * self.ratio) - r.width
        y = (r.height * self.ratio) - r.height
        rect1 = rectPool.get(r.x - int(x*0.5), r.y - int(y*0.5),
                             r.width + int(x), r.height + int(y))
        r = sprite2.rect
        x = (r.width * self.ratio) - r.width
        y = (r.height * self.ratio) - r.height
        rect2 = rectPool.get(r.x - int(x*0.5), r.y - int(y*0.5),
                             r.width + int(x), r.height + int(y))
        collide = (rect1._x < (rect2._x + rect2._width) and
                   rect2._x < (rect1._x + rect1._width) and
                   rect1._y < (rect2._y + rect2._height) and
                   rect2._y < (rect1._y + rect1._height))
        rectPool.append(rect1)
        rectPool.append(rect2)
        return collide


def collide_circle(sprite1, sprite2):
    """
    Sprite collision function.

    Check two sprites intersect by checking by intersection of circle around their centers.
    Will use sprite radius attribute or circle will encompass rect attribute.
    Can be used as spritecollide callback function.
    """
    if hasattr(sprite1, 'radius'):
        radius1 = sprite1.radius
    else:
        radius1 = (((((sprite1.rect.width)**2)
                   + ((sprite1.rect.height)**2))**0.5) * 0.5)
    if hasattr(sprite2, 'radius'):
        radius2 = sprite2.radius
    else:
        radius2 = (((((sprite2.rect.width)**2)
                   + ((sprite2.rect.height)**2))**0.5) * 0.5)
    sx1 = (sprite1.rect.x + int(sprite1.rect.width * 0.5))
    sy1 = (sprite1.rect.y + int(sprite1.rect.height * 0.5))
    sx2 = (sprite2.rect.x + int(sprite2.rect.width * 0.5))
    sy2 = (sprite2.rect.y + int(sprite2.rect.height * 0.5))
    return (((sx1 - sx2)**2 + (sy1 - sy2)**2)) < (radius1**2 + radius2**2)


def collide_circle_ratio(ratio):
    """
    Sprite collision function.

    Return a callable that checks two sprites intersect by checking by intersection of circle around their centers.
    The ratio attribute will determine scaling of the circle, where 1.0 is same size.
    Will use sprite radius attribute or circle will encompass rect attribute.
    Can be used as spritecollide callback function.
    """
    obj = _collide_circle_ratio(ratio)
    return lambda sprite1,sprite2: obj.__call__(sprite1,sprite2)


class _collide_circle_ratio:

    __slots__ = ['ratio']

    def __init__(self, ratio):
        self.ratio = ratio

    def __call__(self, sprite1, sprite2):
        if hasattr(sprite1, 'radius'):
            radius1 = sprite1.radius * self.ratio
        else:
            radius1 = (((((sprite1.rect.width)**2)
                       + ((sprite1.rect.height)**2))**0.5) * 0.5 * self.ratio)
        if hasattr(sprite2, 'radius'):
            radius2 = sprite2.radius * self.ratio
        else:
            radius2 = (((((sprite2.rect.width)**2)
                       + ((sprite2.rect.height)**2))**0.5) * 0.5 * self.ratio)
        sx1 = (sprite1.rect.x + int(sprite1.rect.width * 0.5))
        sy1 = (sprite1.rect.y + int(sprite1.rect.height * 0.5))
        sx2 = (sprite2.rect.x + int(sprite2.rect.width * 0.5))
        sy2 = (sprite2.rect.y + int(sprite2.rect.height * 0.5))
        return ((sx1 - sx2)**2 + (sy1 - sy2)**2) < (radius1**2 + radius2**2)


def collide_mask(sprite1, sprite2):
    """
    Sprite collision function.

    Check if mask of sprites intersect.
    Will use sprite mask attribute or mask generated from image attribute.
    Can be used as spritecollide callback function.
    """
    if hasattr(sprite1, 'mask'):
        mask1 = sprite1.mask
    else:
        mask1 = mask.from_surface(sprite1.image)
    if hasattr(sprite2, 'mask'):
        mask2 = sprite2.mask
    else:
        mask2 = mask.from_surface(sprite2.image)
    if mask1.overlap(mask2,
        (sprite2.rect.x-sprite1.rect.x, sprite2.rect.y-sprite1.rect.y)):
        return True
    else:
        return False


def groupcollide(group1, group2, dokill1, dokill2):
    """
    Sprite collision function.

    Return dictionary of sprites in group1 with list of sprites in group2 that intersect.
    Use dictionary get method to retrieve intersecting sprites for a sprite key.
    The dokill argument is a bool, True removes sprites that collide from all groups.
    """
    collide = Dict()
    collision = False
    for sprite1 in group1:
        rect1 = sprite1.rect
        for sprite2 in group2:
            rect2 = sprite2.rect
            if (rect1._x < (rect2._x + rect2._width) and
                rect2._x < (rect1._x + rect1._width) and
                rect1._y < (rect2._y + rect2._height) and
                rect2._y < (rect1._y + rect1._height)):
                if sprite1 not in collide:
                    collide.setdefault(sprite1, [])
                collide.get(sprite1).append(sprite2)
                collision = True
    if collision:
        if dokill1:
            for sprite1 in collide.keys():
                sprite1.kill()
        if dokill2:
            for sprite1 in collide.keys():
                for sprite2 in collide.get(sprite1):
                    sprite2.kill()
    return collide


def spritecollideany(sprite, group):
    """
    Sprite collision function.

    Check if sprite intersect with any sprites in group.
    """
    rect1 = sprite.rect
    for _sprite in group:
        rect2 = _sprite.rect
        if (rect1._x < (rect2._x + rect2._width) and
            rect2._x < (rect1._x + rect1._width) and
            rect1._y < (rect2._y + rect2._height) and
            rect2._y < (rect1._y + rect1._height)):
            return True
    return False

