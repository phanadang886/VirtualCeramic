FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html style.css home.css checkout.css site.js account.js checkout.js /usr/share/nginx/html/
COPY assets/[1-5].jpg assets/bg_login.png assets/logo.png /usr/share/nginx/html/assets/
COPY assets/home/ /usr/share/nginx/html/assets/home/
EXPOSE 80
