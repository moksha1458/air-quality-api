
"""Deprecated restoration helper; intentionally does not overwrite main.py."""

if __name__ == "__main__":
    raise SystemExit(
        "This legacy restore helper is disabled. "
        "Restore a known Git revision manually after reviewing its changes."
    )


# """Restore the complete normalized AirCheck main.py and add GET /snapshot.
# Run in the backend folder containing prediction.py, models.py and main.py.
# """
# import ast
# from pathlib import Path
# from datetime import datetime
# from urllib.request import urlopen

# URL = 'https://raw.githubusercontent.com/moksha1458/air-quality-api/1dc874274b6d10daba0e428a71625b9ed5d75313/main.py'
# IMPORTS = '''from typing import Optional
# from datetime import datetime
# from fastapi import Query
# from fastapi.encoders import jsonable_encoder
# from prediction import predict_snapshot

# '''
# ENDPOINT = '''# Dashboard snapshot: read-only model output; no database writes.
# @app.get("/snapshot")
# def snapshot(
#     date: Optional[str] = Query(None),
#     before: int = Query(7, ge=0, le=30),
#     after: int = Query(7, ge=0, le=30),
# ):
#     normalized_date = datetime.now().strftime("%d-%m-%Y")
#     if date is not None:
#         for date_format in ("%d-%m-%Y", "%Y-%m-%d"):
#             try:
#                 normalized_date = datetime.strptime(date, date_format).strftime("%d-%m-%Y")
#                 break
#             except ValueError:
#                 continue
#         else:
#             raise HTTPException(status_code=400, detail="Use DD-MM-YYYY or YYYY-MM-DD")
#     try:
#         result = jsonable_encoder(predict_snapshot(normalized_date, before, after))
#     except (ValueError, KeyError) as error:
#         raise HTTPException(status_code=400, detail=str(error)) from error
#     except Exception as error:
#         logger.exception("Snapshot generation failed")
#         raise HTTPException(status_code=500, detail="Unable to generate dashboard snapshot") from error
#     if not isinstance(result, dict) or not result.get("cities") or not isinstance(result.get("dates"), list):
#         raise HTTPException(status_code=500, detail="Invalid dashboard snapshot response")
#     return result


# '''

# def routes(src):
#     return {(d.func.attr, d.args[0].value) for n in ast.walk(ast.parse(src)) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) for d in n.decorator_list if isinstance(d,ast.Call) and isinstance(d.func,ast.Attribute) and isinstance(d.func.value,ast.Name) and d.func.value.id=='app' and d.args and isinstance(d.args[0],ast.Constant)}

# def build(source):
#     expected={('get','/'),('get','/health'),('get','/cities'),('get','/pollutants'),('post','/predict'),('get','/history'),('get','/history/{prediction_id}'),('put','/history/{prediction_id}'),('delete','/history/{prediction_id}'),('get','/statistics')}
#     original=routes(source)
#     if not expected <= original or ('get','/snapshot') in original:
#         raise ValueError('Unexpected source routes; no file changed.')
#     if source.count('import os\n') != 1 or source.count('@app.post("/predict")') != 1:
#         raise ValueError('Unexpected source layout; no file changed.')
#     result=source.replace('import os\n', 'import os\n'+IMPORTS,1).replace('@app.post("/predict")',ENDPOINT+'@app.post("/predict")',1)
#     compile(result,'main.py','exec')
#     if routes(result) != original | {('get','/snapshot')}:
#         raise ValueError('Route validation failed; no file changed.')
#     return result

# def main():
#     folder=Path.cwd()
#     for filename in ('main.py','models.py','prediction.py','database.py'):
#         if not (folder/filename).is_file():
#             raise SystemExit('Run this script from the backend folder; missing '+filename)
#     prediction_tree=ast.parse((folder/'prediction.py').read_text(encoding='utf-8-sig'))
#     if not any(isinstance(n,ast.FunctionDef) and n.name=='predict_snapshot' for n in prediction_tree.body):
#         raise SystemExit('prediction.py has no predict_snapshot function. No file changed.')
#     with urlopen(URL,timeout=30) as response:
#         old=response.read().decode('utf-8-sig')
#     new=build(old)
#     target=folder/'main.py'
#     backup=folder/('main_backup_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.py')
#     backup.write_bytes(target.read_bytes())
#     target.write_text(new,encoding='utf-8')
#     print('Created:',target)
#     print('Backup:',backup)
#     print('Python syntax and all 11 API routes verified. Live API and database not tested.')

# if __name__=='__main__':
#     main()
