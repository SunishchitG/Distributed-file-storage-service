import os

from fastapi import Depends, FastAPI, Form, Request, UploadFile
from fastapi import File as FastAPIFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy.orm import Session

from db import File as FileRecord
from db import User, init_db
from storage import (
    generate_presigned_url,
    get_local_file_path,
    is_remote_storage,
    upload_file_obj,
)
from auth import create_user, authenticate_user, get_db, get_logged_in_user

app = FastAPI()
app.add_middleware(SessionMiddleware, secret_key="supersecret-session-key")
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")

init_db()

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", 50 * 1024 * 1024))  # 50MB default

@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    user = get_logged_in_user(request, db)
    if not user:
        return RedirectResponse("/login", status_code=303)
    if user.is_admin or user.role == "admin":
        return RedirectResponse("/admin", status_code=303)
    return RedirectResponse("/user", status_code=303)

@app.get("/login", response_class=HTMLResponse)
def get_login(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.post("/login", response_class=HTMLResponse)
def post_login(request: Request, db: Session = Depends(get_db),
               email: str = Form(...), password: str = Form(...)):
    user = authenticate_user(db, email, password)
    if not user:
        existing = db.query(User).filter(User.email == email).first()
        if not existing:
            return RedirectResponse(f"/register?prefill_email={email}", status_code=303)
        return templates.TemplateResponse("login.html", {"request": request, "error": "Invalid credentials"})
    request.session["user_email"] = user.email
    return RedirectResponse("/", status_code=303)

@app.get("/register", response_class=HTMLResponse)
def get_register(request: Request, prefill_email: str = ""):
    return templates.TemplateResponse("register.html", {"request": request, "prefill_email": prefill_email})

@app.post("/register", response_class=HTMLResponse)
def post_register(request: Request, db: Session = Depends(get_db),
                  username: str = Form(...), email: str = Form(...), password: str = Form(...)):
    if db.query(User).filter((User.email == email) | (User.username == username)).first():
        return templates.TemplateResponse("register.html", {
            "request": request,
            "error": "Email or username already in use!",
            "prefill_email": email
        })
    user = create_user(db, username=username, email=email, password=password, role="user")
    request.session["user_email"] = user.email
    return RedirectResponse("/", status_code=303)

@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)

@app.get("/user", response_class=HTMLResponse)
def user_panel(request: Request, db: Session = Depends(get_db)):
    user = get_logged_in_user(request, db)
    if not user or user.is_admin or user.role == "admin":
        return RedirectResponse("/login", status_code=303)
    files = db.query(FileRecord).filter_by(user_id=user.id).all()
    return templates.TemplateResponse("user_panel.html", {"request": request, "user": user, "files": files})

@app.post("/upload/", response_class=HTMLResponse)
def upload(
    request: Request,
    db: Session = Depends(get_db),
    file: UploadFile = FastAPIFile(...),
):
    user = get_logged_in_user(request, db)
    if not user:
        return RedirectResponse("/login", status_code=303)

    if not file.filename:
        return templates.TemplateResponse(
            "user_panel.html",
            {
                "request": request,
                "user": user,
                "files": db.query(FileRecord).filter_by(user_id=user.id).all(),
                "upload_error": "Please choose a file before uploading.",
            },
        )

    storage_path = f"{user.id}/{file.filename}-{os.urandom(8).hex()}"

    try:
        file.file.seek(0, os.SEEK_END)
        size = file.file.tell()
        file.file.seek(0)

        if size == 0:
            raise ValueError("The uploaded file is empty.")
        if size > MAX_UPLOAD_BYTES:
            raise ValueError(
                f"File too large ({size} bytes). Max allowed is {MAX_UPLOAD_BYTES} bytes."
            )

        upload_file_obj(file.file, storage_path)

        meta = FileRecord(
            filename=file.filename,
            user_id=user.id,
            storage_path=storage_path,
            size=size
        )
        db.add(meta)
        db.commit()
        db.refresh(meta)

    except Exception as e:
        files = db.query(FileRecord).filter_by(user_id=user.id).all()
        return templates.TemplateResponse("user_panel.html", {
            "request": request,
            "user": user,
            "files": files,
            "upload_error": f"Upload failed: {e}"
        })

    return RedirectResponse("/user", status_code=303)

@app.get("/download/{file_id}")
def download_file(file_id: int, request: Request, db: Session = Depends(get_db)):
    user = get_logged_in_user(request, db)
    meta = db.query(FileRecord).filter_by(id=file_id).first()
    if not meta:
        return HTMLResponse("File does not exist", status_code=404)
    if user is None or (meta.user_id != user.id and not (user.is_admin or user.role == "admin")):
        return HTMLResponse("Unauthorized", status_code=403)

    try:
        if is_remote_storage():
            url = generate_presigned_url(meta.storage_path)
            return RedirectResponse(url, status_code=303)

        local_path = get_local_file_path(meta.storage_path)
        if not local_path.exists():
            return HTMLResponse("File is missing from storage.", status_code=404)
        return FileResponse(
            path=local_path,
            media_type="application/octet-stream",
            filename=meta.filename,
        )
    except Exception as e:
        return HTMLResponse(f"Download failed: {e}", status_code=500)

@app.get("/admin", response_class=HTMLResponse)
def admin_panel(request: Request, db: Session = Depends(get_db)):
    user = get_logged_in_user(request, db)
    if not user or not (user.is_admin or user.role == "admin"):
        return RedirectResponse("/login", status_code=303)
    files = db.query(FileRecord).all()
    users = db.query(User).all()
    return templates.TemplateResponse("admin_panel.html", {
        "request": request,
        "user": user,
        "files": files,
        "users": users
    })
