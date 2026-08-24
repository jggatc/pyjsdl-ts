#Copyright (c) 2021 - MIT License

canvas = None

frame = None

event = None


def get_canvas():
    """
    Return Canvas object.
    """
    return canvas


def get_frame():
    """
    Return Webpage frame.
    """
    return frame


def set_env(key, val):
    global canvas, frame, event
    if key == 'canvas':
        canvas = val
    elif key == 'frame':
        frame = val
    elif key == 'event':
        event = val

