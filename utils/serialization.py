import json
import datetime
import numpy as np
import pandas as pd


def to_python(obj):
    """Convert numpy/pandas scalar to native Python type."""
    if hasattr(obj, "item"):
        return obj.item()
    return obj


class CustomJSONEncoder(json.JSONEncoder):
    """JSON encoder that handles pandas/numpy types.

    NaN and Inf values are serialized as ``null`` so that LLMs can
    distinguish missing data from actual zero values.
    """

    def default(self, obj):
        if isinstance(obj, (pd.DataFrame, pd.Series)):
            return json.loads(obj.to_json())
        if isinstance(obj, np.ndarray):
            return [None if (np.isnan(v) or np.isinf(v)) else v for v in obj.tolist()]
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.floating):
            if np.isnan(obj) or np.isinf(obj):
                return None
            return float(obj)
        if isinstance(obj, (np.bool_,)):
            return bool(obj)
        if isinstance(obj, datetime.datetime):
            return obj.strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(obj, datetime.date):
            return obj.strftime("%Y-%m-%d")
        if isinstance(obj, pd.Timestamp):
            return obj.strftime("%Y-%m-%d %H:%M:%S")
        try:
            if pd.isna(obj):
                return None
        except (TypeError, ValueError):
            pass
        return super().default(obj)
