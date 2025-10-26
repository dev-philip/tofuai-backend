## How to run the project

1. Clone repo
2. Create a New Conda Environment
   `conda create -n tofu-ai-env python=3.11`
3. Create a New Conda Environment
   `conda activate tofu-ai-env`

4. Install pip inside the conda environment (optional, but safe to check)
   `conda install pip`

5. Install your dependencies from requirements.txt
   `pip install -r requirements.txt`

6. Copy `isrgrootx1.pem` file from the root project and put it in this location in your local system `C:\certs\isrgrootx1.pem`. This applies to only windows user. For other operating system and For troubleshooting tip for TLS connection with TIDB use this link : https://docs.pingcap.com/tidbcloud/secure-connections-to-serverless-clusters/

7. Start Project Server :
   `uvicorn app.main:app --reload`

## Other Conda Commands

1. Create a New Conda Environment
   `conda create -n tofu-ai-env python=3.11 -y`
2. Create a New Conda Environment
   `conda activate tofu-ai-env`

3. Install pip inside the conda environment (optional, but safe to check)
   `conda install pip`

4. Install your dependencies from requirements.txt
   `pip install -r requirements.txt`

5. Verify Installed Packages
   `pip list`

6. If you want to save the exact environment for others to use with Conda, you can later export:
   `conda env export > environment.yml`
   OR recreate it using:
7. `conda env create -f environment.yml`

8. Use pip install and add package to requirement.txt file
   `pip install pydantic-settings`
   `echo pydantic-settings >> requirements.txt`
   OR Option 2: Re-freeze your environment. After installing the package, run:
   `pip freeze > requirements.txt`
   Note : This overwrites requirements.txt with everything currently installed in your environment — good for syncing it all, but might include extras you don’t want.

9. Start Project Server :
   `conda activate tofu-ai-env`
   `uvicorn app.main:app --reload`

## Some endpoint to check

http://127.0.0.1:8000 → Welcome message
http://127.0.0.1:8000/docs → Swagger UI

```

```
