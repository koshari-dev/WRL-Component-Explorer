from pathlib import Path
import filecmp
import os
import tempfile


def write_obj_if_changed(output, header_lines, vertices, faces):
    """
    Write an OBJ to a temporary file, retain an identical existing file,
    and atomically replace a different or incomplete output.
    """
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)

    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{output.name}.",
        suffix=".tmp",
        dir=output.parent
    )
    temporary = Path(temporary_name)

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as obj:
            for line in header_lines:
                obj.write(line)

            for vertex in vertices:
                obj.write(
                    "v {:.9g} {:.9g} {:.9g}\n".format(*vertex)
                )

            for face in faces:
                obj.write("f " + " ".join(map(str, face)) + "\n")

            obj.flush()
            os.fsync(obj.fileno())

        if output.is_file() and filecmp.cmp(
            temporary, output, shallow=False
        ):
            temporary.unlink()
            return False

        os.replace(temporary, output)
        return True

    finally:
        if temporary.exists():
            temporary.unlink()
