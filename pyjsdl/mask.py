"""
**Mask module**

The module provides surface mask functionality.
"""

from pyjsdl.pyjsarray import BitSet
from pyjsdl.color import Color
from pyjsdl.pylib import int
from pyjsdl.surface import Surface
from pyjsdl import constants as Const


def from_surface(surface, threshold=127):
    """
    Mask from surface.

    Return Mask derived from surface using alpha transparency.
    Optional argument to set alpha threshold.
    """
    mask = Mask((surface.width, surface.height))
    if not mask.bit:
        return None
    imagedata = surface.getImageData(0, 0, surface.width, surface.height)
    data = imagedata.data
    width, height = surface.width*4, surface.height
    for y in range(0, height):
        xpix = 0
        i = (y*width)+3
        bitset = mask.bit[y]
        bit = bitset._bit
        _data = bitset._data
        for x in range(0, width, 4):
            if data[i+x] > threshold:
                index = ~(~(xpix/bit))
                _data[index] = _data[index] | bitset._bitmask[xpix%bit]
            xpix += 1
    return mask


def from_threshold(surface, color, threshold=(0,0,0,255)):
    """
    Mask from surface.

    Return Mask from surface using a given color.
    Optional threshold argument to set color range and alpha threshold.
    """
    mask = Mask((surface.width, surface.height))
    if not mask.bit:
        return None
    imagedata = surface.getImageData(0, 0, surface.width, surface.height)
    data = imagedata.data
    if (threshold[0] == 0 and threshold[1] == 0 and
            threshold[2] == 0 and threshold[3] == 255):
        color = Color(color)
        width, height = surface.width*4, surface.height
        for y in range(0, height):
            xpix = 0
            i = y*width
            bitset = mask.bit[y]
            bit = bitset._bit
            _data = bitset._data
            for x in range(0, width, 4):
                ix = i+x
                if (data[ix] == color.r and
                    data[ix+1] == color.g and
                    data[ix+2] == color.b and
                    data[ix+3] >= threshold[3]):
                    index = ~(~(xpix/bit))
                    _data[index] = _data[index] | bitset._bitmask[xpix%bit]
                xpix += 1
    else:
        color = Color(color)
        col = {}
        col['r1'] = color.r - threshold[0] - 1
        col['r2'] = color.r + threshold[0] + 1
        col['g1'] = color.g - threshold[1] - 1
        col['g2'] = color.g + threshold[1] + 1
        col['b1'] = color.b - threshold[2] - 1
        col['b2'] = color.b + threshold[2] + 1
        col['a'] = threshold[3] - 1
        width, height = surface.width*4, surface.height
        for y in range(0, height):
            xpix = 0
            i = y*width
            bitset = mask.bit[y]
            bit = bitset._bit
            _data = bitset._data
            for x in range(0, width, 4):
                ix = i+x
                if ((col['r1'] < data[ix] < col['r2']) and
                    (col['g1'] < data[ix+1] < col['g2']) and
                    (col['b1'] < data[ix+2] < col['b2']) and
                    (data[ix+3] > col['a'])):
                    index = ~(~(xpix/bit))
                    _data[index] = _data[index] | bitset._bitmask[xpix%bit]
                xpix += 1
    return mask


class Mask:
    """
    Mask object.
    """

    def __init__(self, size):
        """
        Initialize Mask object.

        The size argument is (width, height) of the mask.
        The mask is represented by a list of Bitset.
        """
        self.width = int(size[0])
        self.height = int(size[1])
        self.bit = []
        for bitset in range(self.height):
            self.bit.append(BitSet(self.width))

    def __str__(self):
        return self.toString()

    def __repr__(self):
        return '{}({})'.format(self.__class__, repr(self.__dict__))

    def get_size(self):
        """
        Return width, height of mask.
        """
        return (self.width, self.height)

    def get_at(self, pos):
        """
        Return bit setting for given pos.
        """
        return self.bit[pos[1]].get(pos[0])

    def set_at(self, pos, value=1):
        """
        Set bit for given pos.

        Optional value to set bit, either 1 or 0, defaults to 1.
        """
        self.bit[pos[1]].set(pos[0], value)
        return None

    def fill(self):
        """
        Fill mask.
        """
        for bitset in self.bit:
            bitset.fill()
        return None

    def clear(self):
        """
        Clear mask.
        """
        for bitset in self.bit:
            bitset.clear()
        return None

    def invert(self):
        """
        Invert bit value in mask.
        """
        for bitset in self.bit:
            bitset.flip(0,self.width)
        return None

    def count(self):
        """
        Return count of true bits in mask.
        """
        true_bits = 0
        for bitset in self.bit:
            true_bits += bitset.cardinality()
        return true_bits

    def overlap(self, mask, offset):
        """
        Return True if mask at offset position overlap with this mask.
        """
        if offset[0] > 0:
            x1 = offset[0]
            x2 = 0
        else:
            x1 = 0
            x2 = -offset[0]
        if offset[1] > 0:
            y1 = offset[1]
            y2 = 0
        else:
            y1 = 0
            y2 = -offset[1]
        w = min(self.width-x1, mask.width-x2)
        h = min(self.height-y1, mask.height-y2)
        if w > 0 and h > 0:
            for y in range(h):
                if self.bit[y1+y].get(x1, x1+w).intersects(
                              mask.bit[y2+y].get(x2, x2+w)):
                    return True
        return None

    # __pragma__ ('kwargs')

    def to_surface(self, surface=None, setcolor=(255,255,255,255),
                   unsetcolor=(0,0,0,255), dest=(0,0)):
        """
        Draw mask on surface.

        Optional surface argument to draw on an existing surface, default
        to create a new surface of mask size. Optional setcolor/unsetcolor
        arguments to color set/unset bit pixels, a None color to leave
        associated surface pixels unmodified. Optional dest argument to set
        (x, y) or Rect position on surface of mask topleft.
        Return Surface with mask drawn.
        """
        if setcolor is None and unsetcolor is None:
            return surface
        if surface is None:
            surface = Surface((self.width, self.height), Const.SRCALPHA)
        destx = int(dest[0])
        desty = int(dest[1])
        x1 = destx if destx > 0 else 0
        y1 = desty if desty > 0 else 0
        x2 = self.width + destx
        y2 = self.height + desty
        if x2 > surface.width:
            x2 = surface.width
        if y2 > surface.height:
            y2 = surface.height
        if x1 >= x2 or y1 >= y2:
            return surface
        xm = x1 - destx
        ym = y1 - desty
        w, h = x2-x1, y2-y1
        imagedata = surface.getImageData(x1, y1, w, h)
        data = imagedata.data
        draw_set = setcolor is not None
        draw_unset = unsetcolor is not None
        if draw_set:
            setc = Color(setcolor)
            sr, sg, sb, sa = setc.r, setc.g, setc.b, setc.a
        if draw_unset:
            unsetc = Color(unsetcolor)
            ur, ug, ub, ua = unsetc.r, unsetc.g, unsetc.b, unsetc.a
        width4 = w*4
        for y in range(0, h):
            bitset = self.bit[ym+y]
            i = y*width4
            for x in range(0, w):
                ix = i + (x*4)
                if bitset.get(xm+x):
                    if draw_set:
                        data[ix] = sr
                        data[ix+1] = sg
                        data[ix+2] = sb
                        data[ix+3] = sa
                elif draw_unset:
                    data[ix] = ur
                    data[ix+1] = ug
                    data[ix+2] = ub
                    data[ix+3] = ua
        surface.putImageData(imagedata, x1, y1)
        return surface

    # __pragma__ ('nokwargs')

    def toString(self, bit=('1','0')):
        """
        Return string representation of mask.

        Optional bit argument specify bit character.
        """
        cbit = {True:bit[0], False:bit[1]}
        cbitset = []
        for bitset in self.bit:
            cbitset.append('\n')
            cbitset.extend([cbit[bitset.get(i)]
                            for i in range(self.width)])
        bitstr = ''.join(cbitset)
        return bitstr

