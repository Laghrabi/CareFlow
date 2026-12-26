from django.contrib.auth.base_user import BaseUserManager

class UserManager(BaseUserManager):
    """
    Manage the creation of regular users and superusers.

    Validate required user information, normalize email addresses,
    securely hash passwords, and enforce account activation and
    administrative privilege requirements.
    """

    def create_user(self, email, password=None, **extra_fields):
        """Create a user with a nonblank email address and name.

        Normalize the email and save through the manager's database alias.
        The account defaults to inactive. A missing password creates an
        unusable password.
        """

        if not isinstance(email, str) or not email.strip():
            raise ValueError("An email address is required")
        
        name = extra_fields.get("name")
        if not isinstance(name, str) or not name.strip():
             raise ValueError("A name is required")
        
        extra_fields.setdefault("is_active", False)
        email = email.strip()
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)

        return user
    
    def create_superuser(self, email, password, **extra_fields):
        """
        Create and save an active, approved superuser.

        Set the required administrative privileges and account status,
        validate the provided values, and delegate user creation to
        create_user().
        """
        
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("approval_status", "approved")

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True")

        if extra_fields.get("is_superuser") is not True:
                raise ValueError("Superuser must have is_superuser=True")
        
        if not isinstance(password, str) or not password.strip():
            raise ValueError("A password is required")
        
        if extra_fields.get("is_active") is not True:
            raise ValueError("Superuser must have is_active=True")
        
        if extra_fields.get("approval_status") != "approved":
            raise ValueError("Superuser must have approval_status='approved'")

        return self.create_user(email, password, **extra_fields)