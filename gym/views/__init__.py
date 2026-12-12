"""View del package gym, suddivise per dominio.

Le viste restano accessibili come gym.views.<nome> (urls.py invariato).
"""

from .dashboard import dashboard
from .exercises import (
    exercise_autocomplete,
    exercise_create,
    exercise_delete,
    exercise_edit,
    exercise_list,
    exercise_merge,
)
from .logs import (
    log_create,
    log_delete,
    log_edit,
)
from .plans import (
    plan_create,
    plan_delete,
    plan_detail,
    plan_edit,
    plan_folder_create,
    plan_folder_delete,
    plan_folder_rename,
    plan_folder_reorder,
    plan_list,
    plan_list_reorder,
    plan_reorder,
    planned_exercise_add,
    planned_exercise_edit,
    planned_exercise_remove,
)
from .plans_io import (
    plan_export,
    plan_import,
)
from .profile import physical_profile
from .progress import (
    exercise_progress,
    progress_overview,
)
from .pwa import service_worker
from .sessions import (
    session_create,
    session_day_detail,
    session_delete,
    session_import,
    session_template_download,
    workout_calendar,
)
from .videos import (
    exercise_video_remove,
    exercise_video_set,
    toggle_video_admin,
)

__all__ = [
    "dashboard",
    "plan_list",
    "plan_create",
    "plan_detail",
    "plan_edit",
    "plan_delete",
    "plan_list_reorder",
    "plan_folder_reorder",
    "plan_folder_create",
    "plan_folder_rename",
    "plan_folder_delete",
    "planned_exercise_add",
    "planned_exercise_edit",
    "plan_reorder",
    "planned_exercise_remove",
    "log_create",
    "log_edit",
    "log_delete",
    "exercise_progress",
    "progress_overview",
    "exercise_list",
    "exercise_autocomplete",
    "exercise_create",
    "exercise_edit",
    "exercise_delete",
    "exercise_merge",
    "service_worker",
    "plan_export",
    "plan_import",
    "session_template_download",
    "session_create",
    "session_delete",
    "workout_calendar",
    "session_day_detail",
    "session_import",
    "exercise_video_set",
    "exercise_video_remove",
    "toggle_video_admin",
    "physical_profile",
]
