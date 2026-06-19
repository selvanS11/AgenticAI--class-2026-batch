import streamlit as st
import os, io
import PyPDF2
from database import DataBase
from agents import ExpertAgent
import mcp_client as mcp

st.set_page_config(page_title="Job Assistent")
db = DataBase()
expert = ExpertAgent()

# ── SESSION STATE ──
if "logged_in" not in st.session_state:
    st.session_state.update({
        "logged_in": False,
        "user_data": None,
        "jobs": []
    })

def login_page():
    st.title("Job assistent-Welcome")
    tab1, tab2 = st.tabs(["Login", "Create Account"])

    with tab2:
        with st.form("Register_form"):
            new_name = st.text_input("User Name")
            new_email = st.text_input("Email ID")
            new_pass = st.text_input("Password", type="password")
            if st.form_submit_button("Register"):
                print(f"\n[DEBUG REGISTER] Registration attempt")
                print(f"[DEBUG REGISTER] Name: {new_name}")
                print(f"[DEBUG REGISTER] Email: {new_email}")
                print(f"[DEBUG REGISTER] Password length: {len(new_pass) if new_pass else 0}")
                
                if new_name and new_email and new_pass:
                    # Check if user already exists
                    existing_user = db.get_user_by_email(new_email.strip())
                    if existing_user:
                        print(f"[DEBUG REGISTER] User already exists: {new_email}")
                        st.error("This email is already registered. Please login or use a different email.")
                    else:
                        db.save_user(name=new_name.strip(), email=new_email.strip(), password=new_pass, role="user")
                        st.success("Account created successfully! Please login.")
                else:
                    st.error("Missing required fields.")    

    with tab1:
        with st.form("Login_form"):
            email = st.text_input("Email ID")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Login")
        
        if submitted:
            print(f"\n[DEBUG LOGIN] Login attempt started")
            print(f"[DEBUG LOGIN] Email entered: '{email}'")
            print(f"[DEBUG LOGIN] Password length: {len(password)}")
            
            if not email:
                st.error("Please enter your email address.")
            elif not password:
                st.error("Please enter your password.")
            else:
                result = db.verify_login(email.strip(), password)
                
                if result["success"]:
                    print(f"[DEBUG LOGIN] Login successful for: {email}")
                    st.session_state.logged_in = True
                    st.session_state.user_data = result["user"]
                    st.rerun()
                else:
                    print(f"[DEBUG LOGIN] Login failed for: {email} - Reason: {result['error']}")
                    
                    if result["error"] == "email_not_found":
                        st.error("This email is not registered. Please create an account first.")
                    elif result["error"] == "wrong_password":
                        st.error("Incorrect password. Please try again.")
                    else:
                        st.error("Login failed. Please check your credentials.")

if not st.session_state.logged_in:
    login_page()
else:
    current_user = st.session_state.user_data

    with st.sidebar:
        st.write(f"Welcome, **{current_user.user_name}**")
        if st.button("Logout"):
            st.session_state.logged_in = False
            st.session_state.user_data = None
            st.rerun()
    
    tab_search, tab_applied, tab_profile = st.tabs(["Search Jobs", "Job Status", "Profile"])

    with tab_search:
        st.subheader("Smart Job Search")
        st.info("**Hint:** Better search type like 'role and location'..")
        
        c1, c2, c3 = st.columns([3, 2, 1])
        role = c1.text_input("Job Role/Keywords", placeholder="E.G., Data Scientist")
        loc = c2.text_input("Job Location", placeholder="e.g., Bangalore")

        if c3.button("Search Jobs", use_container_width=True):
            with st.spinner("Searching for jobs"):
                if not role.strip() or not loc.strip():
                    st.warning("Please enter both Job Role and Location.")
                else:
                    res = mcp.search_jobs_combined(role.strip(), loc.strip())

                    if res.get("error"):
                        st.session_state.jobs = []
                        st.error(f"Job search failed: {res['error']}")
                    elif res and "jobs" in res and res["jobs"]:
                        st.session_state.jobs = res["jobs"][:3]
                        st.rerun()
                    else:
                        st.session_state.jobs = []
                        st.warning("No jobs found. Try different keywords or location.")

        if st.session_state.jobs:
            st.divider()
            for i, job in enumerate(st.session_state.jobs):
                is_easy_apply = bool(job.get("easy_apply"))
                with st.expander(f"{job['title']} at {job['company']}"):
                    st.write(f"**Posted:** {job.get('posted', 'N/A')}")
                    st.write(f"**Description:** {job.get('description', 'N/A')[:200]}...")
                    st.markdown(f"**[View on LinkedIn]({job['link']})**")
                    
                    call_1, call_2 = st.columns(2)
                    with call_1:
                        if st.button(f"Explain Job", key=f"exp_{i}"):
                            explanation = expert.explain_job(job['title'], job.get('description', ''))
                            st.info(explanation)
                    with call_2:
                        if is_easy_apply:
                            if st.button(f"Auto Apply", key=f"apply_{i}"):
                                st.session_state.pending_apply = job
                                st.rerun()
                        else:
                            st.info("Easy Apply not available")

        if "pending_apply" in st.session_state and st.session_state.pending_apply:
            job = st.session_state.pending_apply
            st.markdown("---")
            st.warning(f"**Applying for:** {job['title']} at {job['company']}")

            cp1, cp2 = st.columns(2)
            if cp1.button("Yes, Auto Apply"):
                with st.spinner("Applying..."):
                    user_phone = getattr(current_user, 'phone', '')
                    apply_res = mcp.apply_job(job['link'], {"email": current_user.email, "phone": user_phone})
                    
                    if apply_res.get('status') == 'no_easy_apply':
                        st.error("Easy Apply not available.")
                        st.markdown(f"**[Click here to apply manually on LinkedIn]({job['link']})**")
                    elif apply_res.get('status') == 'error':
                        st.error(f"Error: {apply_res.get('message', 'Unknown error')}")
                        st.markdown(f"**[Click here to apply manually on LinkedIn]({job['link']})**")
                    else:
                        st.success("Application started! Check browser to complete.")
                        st.markdown(f"**[Or apply manually here]({job['link']})**")
                    
                    del st.session_state.pending_apply
                    st.rerun()
            if cp2.button("Cancel"):
                del st.session_state.pending_apply
                st.rerun()

    with tab_applied:
        st.subheader("Application Status")
        st.info("Track your job applications here")

    with tab_profile:
        st.subheader("Your Profile Details")
        st.write(f"**Name:** {current_user.user_name}")
        st.write(f"**Email:** {current_user.email}")
        
        st.divider()
        st.markdown("### Resume Management")
        
        if current_user.resume_text:
            st.success("Resume stored in Database")
            if st.button("Show Stored Resume"):
                st.text_area("Resume Content", value=current_user.resume_text, height=200)
        else:
            st.info("No resume uploaded yet.")
        
        res_file = st.file_uploader("Upload Resume (PDF)", type="pdf", key="resume_upload")
        if res_file:
            reader = PyPDF2.PdfReader(io.BytesIO(res_file.read()))
            text = " ".join([p.extract_text() for p in reader.pages if p.extract_text()])
            
            # Clean text - remove NUL characters
            text = text.replace('\x00', '').strip()
            
            db.save_user(name=current_user.user_name, password=current_user.password, 
                email=current_user.email, resume_text=text, pdf_bytes=res_file.getvalue(), role=current_user.user_role)
            st.success("Resume saved successfully!")
            st.rerun()
        